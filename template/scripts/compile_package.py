"""패키지 폴더를 Cython 확장 모듈로 바꾸고 소스 흔적을 지우는 빌드용 스크립트.

- 대상 루트: 설치된 site-packages 또는 펼친 wheel 폴더(``--root``, 같은 뜻 ``--site-packages``)
- 대상: 루트 안 패키지 폴더의 모든 .py(``__main__.py`` 는 컴파일하지 않고 삭제)
- 결과: 모듈별 확장 모듈(``importlib.machinery.EXTENSION_SUFFIXES``:
  Linux ``.so``, Windows ``.pyd``), .py·.c·.pyc·.pyi 없음
- Linux: ``strip --strip-unneeded`` 적용. ``readelf -S`` 로 심볼·디버그 섹션 없음 검사
- 교차 컴파일(``--arch``, 호스트와 다른 CPU): Cython 이 만든 C 는 CPU 와 무관해 그대로 쓰고,
  ``zig cc -target <arch>-linux-gnu.2.28`` 로 확장 모듈을 따로 컴파일(헤더는 그 CPU 용
  python-build-standalone 배포본의 include, 확장자 ``.cpython-<XY>-<arch>-linux-gnu.so``,
  심볼은 링크 때 ``-s`` 로 제거)
- Windows: MSVC 릴리스 빌드(setuptools 기본 플래그, CFLAGS 미사용)라 디버그 정보 없음,
  ``.pdb``·``.lib``·``.exp`` 산출물이 패키지에 없는지 검사
- 바이너리 검사: 원본 docstring 첫 줄·루트 절대 경로가 확장 모듈 안에 없는지
- 대상 패키지 여러 개: ``--package``·``--dist`` 쌍을 반복(같은 순서로 짝지음)
- dist-info: METADATA 본문(README 전문) 제거, ``direct_url.json``(git 설치 주소·커밋) 삭제,
  RECORD 의 지운 파일 줄 제거
- 컴파일러·Cython 필요. 결과는 stdout JSON, 진행은 stderr
"""

from __future__ import annotations

import argparse
import ast
import concurrent.futures
import contextlib
import hashlib
import importlib.machinery
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import urllib.request
from collections.abc import Iterator
from pathlib import Path

log = logging.getLogger("compile_package")

SOURCE_SUFFIXES = (".py", ".c", ".pyc", ".pyi")
# 링커 부산물(MSVC .pdb·.lib·.exp, 목적 파일): 패키지 폴더에 있으면 실패
BUILD_ARTIFACT_SUFFIXES = (".pdb", ".lib", ".exp", ".obj", ".o")
EXTENSION_SUFFIXES = tuple(importlib.machinery.EXTENSION_SUFFIXES)
COMPILER_DIRECTIVES = {
    "language_level": "3",
    "emit_code_comments": False,
    "annotation_typing": False,
}
# 교차 컴파일: glibc 하한(manylinux_2_28)과 컴파일러(PyPI ziglang, 빌드 스크립트가 고정 판을 설치)
CROSS_GLIBC = "2.28"
# python-build-standalone 고정 판: (배포본 파일명, sha256). 헤더(include/)만 쓰고
# 실행 Python 과 같은 3.15.x 여야 함
PBS_TAG = "20261211"
PBS_URL = "https://github.com/astral-sh/python-build-standalone/releases/download"
PBS_ARCHIVES = {
    "aarch64": (
        "cpython-3.15.3+20261211-aarch64-unknown-linux-gnu-install_only.tar.gz",
        "786cb313810cb278545221609c69a71f199291d39e3ffa34101d6d739fb9ac31",
    ),
}
# manylinux 가 허용하는 libc 계열 공유 라이브러리(그 밖은 교차 컴파일 결과에서 실패)
LIBC_FAMILY = frozenset(
    {
        "libc.so.6",
        "libm.so.6",
        "libdl.so.2",
        "libpthread.so.0",
        "librt.so.1",
        "libutil.so.1",
        "ld-linux-aarch64.so.1",
        "ld-linux-x86-64.so.2",
    }
)
# 바이너리 검사에 쓰는 docstring 첫 줄 최소 길이(짧은 문장은 로그 문자열과 우연히 겹칠 수 있음)
MIN_DOCSTRING_PROBE = 8


def find_sources(package_dir: Path) -> tuple[list[Path], list[Path]]:
    """컴파일할 .py 와 컴파일 없이 지울 .py(``__main__.py``) 목록."""
    compile_list: list[Path] = []
    drop_list: list[Path] = []
    for path in sorted(package_dir.rglob("*.py")):
        (drop_list if path.name == "__main__.py" else compile_list).append(path)
    return compile_list, drop_list


def module_name(path: Path, root: Path) -> str:
    """루트 기준 점 표기 모듈 이름(``pkg/__init__.py`` → ``pkg.__init__``)."""
    return ".".join(path.relative_to(root).with_suffix("").parts)


def host_arch() -> str:
    """호스트 CPU 이름(``x86_64``·``aarch64``, Windows ``AMD64`` 는 ``x86_64``)."""
    machine = platform.machine().lower()
    return {"amd64": "x86_64", "arm64": "aarch64"}.get(machine, machine)


def is_cross(arch: str | None) -> bool:
    """대상 CPU 가 호스트와 다른 교차 컴파일 여부(``None`` 은 호스트)."""
    return arch is not None and arch != host_arch()


def ext_suffix(arch: str | None = None) -> str:
    """확장 모듈 파일 확장자(교차 컴파일은 대상 CPU 용 ``.cpython-315-aarch64-linux-gnu.so``)."""
    if not is_cross(arch):
        return EXTENSION_SUFFIXES[0]
    abi = f"cpython-{sys.version_info.major}{sys.version_info.minor}"
    if sysconfig.get_config_var("Py_GIL_DISABLED"):
        abi += "t"
    return f".{abi}-{arch}-linux-gnu.so"


def extension_suffixes(arch: str | None = None) -> tuple[str, ...]:
    """대상 CPU 의 확장 모듈 확장자 목록."""
    return (ext_suffix(arch),) if is_cross(arch) else EXTENSION_SUFFIXES


def is_extension(path: Path, suffixes: tuple[str, ...] = EXTENSION_SUFFIXES) -> bool:
    """확장 모듈 파일 여부(.so·.pyd, 기본은 현재 인터프리터가 읽는 확장자)."""
    return path.is_file() and path.name.endswith(suffixes)


def find_extensions(
    package_dir: Path, suffixes: tuple[str, ...] = EXTENSION_SUFFIXES
) -> list[Path]:
    """패키지 폴더의 확장 모듈 목록."""
    return [p for p in sorted(package_dir.rglob("*")) if is_extension(p, suffixes)]


def docstring_probes(sources: list[Path]) -> list[str]:
    """소스의 모듈·클래스·함수 docstring 첫 줄 목록(바이너리 누출 검사용)."""
    probes: set[str] = set()
    for path in sources:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        nodes = [tree, *ast.walk(tree)]
        for node in nodes:
            if not isinstance(
                node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                continue
            doc = ast.get_docstring(node)
            if not doc:
                continue
            first = doc.strip().splitlines()[0].strip()
            if len(first) >= MIN_DOCSTRING_PROBE:
                probes.add(first)
    return sorted(probes)


def find_binary_hits(objects: list[Path], needles: list[str]) -> list[dict[str, str]]:
    """확장 모듈 바이트 안에 나타난 문자열(UTF-8) 목록."""
    hits: list[dict[str, str]] = []
    encoded = [(n, n.encode("utf-8")) for n in needles if n]
    for obj in objects:
        data = obj.read_bytes()
        hits.extend({"file": obj.name, "text": n} for n, raw in encoded if raw in data)
    return hits


@contextlib.contextmanager
def _working_dir(path: Path) -> Iterator[None]:
    old = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)


def cythonize_sources(sources: list[Path], root: Path) -> list[object]:
    """Cython 변환(.py → .c)만 수행. 이미 만든 .c 가 최신이면 다시 만들지 않음.

    루트로 이동해 상대 경로로 넘김: 바이너리의 소스 경로 표가 ``pkg/mod.py`` 꼴이 되어
    빌드 위치(임시 폴더·사용자 홈) 절대 경로가 남지 않음
    """
    from Cython.Build import cythonize
    from Cython.Compiler import Options
    from setuptools import Extension

    Options.docstrings = False  # 지시어가 아닌 전역 옵션(docstring 을 확장 모듈에 넣지 않음)
    with _working_dir(root):
        extensions = [
            Extension(module_name(p, root), [p.relative_to(root).as_posix()]) for p in sources
        ]
        # nthreads 미사용(주 프로세스에서 변환): Python 3.14+ Linux 기본 시작 방식(forkserver)·
        # Windows(spawn)의 작업 프로세스에는 Options.docstrings 가 전달되지 않아 docstring 이 남음.
        # 병렬은 C 컴파일 단계에서
        return list(cythonize(extensions, compiler_directives=COMPILER_DIRECTIVES, quiet=True))


def generate_c(sources: list[Path], root: Path) -> None:
    """루트 제자리에 .c 만 생성(여러 CPU 가 같은 C 를 쓰도록 한 번만 호출)."""
    cythonize_sources(sources, root)


def build_extensions(sources: list[Path], root: Path, jobs: int, arch: str | None = None) -> None:
    """Cython 변환 + C 컴파일을 루트 제자리에 수행.

    대상 CPU 가 호스트와 다르면(``arch``) zig cc 로 교차 컴파일
    """
    if is_cross(arch):
        assert arch is not None
        modules = cythonize_sources(sources, root)
        compile_cross(modules, root, jobs, arch)
        return

    from setuptools import Distribution
    from setuptools.command.build_ext import build_ext

    modules = cythonize_sources(sources, root)
    with _working_dir(root), tempfile.TemporaryDirectory(prefix="cython-build-") as tmp:
        dist = Distribution({"ext_modules": modules})
        cmd = build_ext(dist)
        cmd.inplace = True
        cmd.build_temp = str(Path(tmp, "temp"))
        # 기본값(cwd/build)이면 루트에 build/ 가 남음
        cmd.build_lib = str(Path(tmp, "lib"))
        cmd.parallel = jobs
        cmd.ensure_finalized()
        cmd.run()


def cross_cache_dir() -> Path:
    """내려받은 헤더 보관 폴더(``E4_CROSS_CACHE``, 기본 ``~/.cache/e4-cross``)."""
    return Path(os.environ.get("E4_CROSS_CACHE") or Path.home() / ".cache" / "e4-cross")


def cross_include_dir(arch: str) -> Path:
    """대상 CPU 용 Python 헤더 폴더(고정 판 배포본을 sha256 대조 뒤 include/ 만 풂)."""
    if arch not in PBS_ARCHIVES:
        raise RuntimeError(f"교차 컴파일 미지원 CPU: {arch}(지원: {', '.join(PBS_ARCHIVES)})")
    name, digest = PBS_ARCHIVES[arch]
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    if f"cpython-{version}." not in name:
        raise RuntimeError(f"헤더 판 불일치: 실행 Python {version}, 고정 배포본 {name}")
    include = cross_cache_dir() / f"pbs-{PBS_TAG}-{arch}" / "include" / f"python{version}"
    if (include / "pyconfig.h").is_file():
        return include
    include.parent.mkdir(parents=True, exist_ok=True)
    url = f"{PBS_URL}/{PBS_TAG}/{name.replace('+', '%2B')}"
    log.info("헤더 내려받기: %s", name)
    with tempfile.TemporaryDirectory(prefix="pbs-", dir=include.parent.parent) as tmp:
        archive = Path(tmp, name)
        with (
            urllib.request.urlopen(url, timeout=300) as resp,
            archive.open("wb") as out,
        ):
            shutil.copyfileobj(resp, out)
        got = hashlib.sha256(archive.read_bytes()).hexdigest()
        if got != digest:
            raise RuntimeError(f"sha256 불일치: {name} 기대 {digest} 실제 {got}")
        with tarfile.open(archive) as tar:
            members = [m for m in tar.getmembers() if m.name.startswith("python/include/")]
            for m in members:
                m.name = m.name.removeprefix("python/")
            tar.extractall(Path(tmp, "x"), members=members, filter="data")
        staged = Path(tmp, "x", "include")
        target = include.parent
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(staged), target)
    if not (include / "pyconfig.h").is_file():
        raise RuntimeError(f"헤더 확인 실패: {include / 'pyconfig.h'} 없음")
    return include


def zig_cc_command(arch: str, include: Path) -> list[str]:
    """zig cc 공통 명령(대상 ``<arch>-linux-gnu.2.28``)."""
    return [
        sys.executable,
        "-m",
        "ziglang",
        "cc",
        "-target",
        f"{arch}-linux-gnu.{CROSS_GLIBC}",
        "-shared",
        "-fPIC",
        "-O2",
        "-g0",
        "-fno-strict-overflow",
        "-DNDEBUG",
        "-I",
        str(include),
        "-s",  # 링크 때 심볼 테이블 제거(x86_64 strip 은 다른 CPU 파일을 못 읽음)
    ]


def compile_cross(modules: list[object], root: Path, jobs: int, arch: str) -> None:
    """생성된 .c 를 대상 CPU 확장 모듈로 컴파일(모듈마다 병렬)."""
    include = cross_include_dir(arch)
    base = zig_cc_command(arch, include)
    suffix = ext_suffix(arch)
    commands = []
    for module in modules:
        name = module.name  # type: ignore[attr-defined]
        c_file = Path(module.sources[0])  # type: ignore[attr-defined]
        if c_file.suffix != ".c":
            raise RuntimeError(f"C 변환 결과 없음: {c_file}")
        commands.append([*base, c_file.as_posix(), "-o", f"{name.replace('.', '/')}{suffix}"])
    # 루트에서 실행: 소스 경로가 상대 경로로 남음
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        for future in [pool.submit(_run_compiler, cmd, root) for cmd in commands]:
            future.result()


def _run_compiler(cmd: list[str], cwd: Path) -> None:
    proc = subprocess.run(cmd, cwd=cwd, check=False, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise RuntimeError(f"zig cc 실패({proc.returncode}): {cmd[-1]}\n{proc.stderr[-2000:]}")


def remove_sources(package_dir: Path) -> list[str]:
    """패키지 폴더의 .py·.c·.pyc·.pyi 와 __pycache__ 삭제, 지운 상대 경로 목록 반환."""
    removed: list[str] = []
    for path in sorted(package_dir.rglob("*")):
        if path.is_file() and path.suffix in SOURCE_SUFFIXES:
            removed.append(path.relative_to(package_dir.parent).as_posix())
            path.unlink()
    for cache in package_dir.rglob("__pycache__"):
        shutil.rmtree(cache)
    return removed


def needs_strip() -> bool:
    """ELF 확장 모듈(Linux) 여부: Windows .pyd(MSVC 릴리스)는 심볼 테이블 없음."""
    return sys.platform.startswith("linux")


def strip_objects(objects: list[Path]) -> None:
    """심볼 테이블·디버그 섹션 제거(.dynsym 의 PyInit_* 는 남음). 호스트 CPU 용 ELF 만."""
    subprocess.run(["strip", "--strip-unneeded", *map(str, objects)], check=True, timeout=300)


def unstripped_objects(objects: list[Path]) -> list[str]:
    """``.symtab``·``.debug_*`` 섹션이 남은 ELF 이름(``readelf -S`` 라 CPU 와 무관)."""
    bad: list[str] = []
    for obj in objects:
        proc = subprocess.run(
            ["readelf", "-S", "--wide", str(obj)],
            check=True,
            capture_output=True,
            text=True,
            timeout=300,
        )
        names = re.findall(r"^\s*\[\s*\d+\]\s+(\S+)", proc.stdout, flags=re.MULTILINE)
        if any(name == ".symtab" or name.startswith(".debug") for name in names):
            bad.append(obj.name)
    return bad


def elf_requirements(objects: list[Path]) -> tuple[list[str], str]:
    """ELF 가 요구하는 (libc 계열 밖 외부 공유 라이브러리, 최대 GLIBC 판). readelf 라 CPU 무관."""
    libs: set[str] = set()
    versions: set[tuple[int, ...]] = set()
    for obj in objects:
        dynamic = subprocess.run(
            ["readelf", "-d", str(obj)],
            check=True,
            capture_output=True,
            text=True,
            timeout=300,
        ).stdout
        libs.update(re.findall(r"Shared library: \[([^\]]+)\]", dynamic))
        verinfo = subprocess.run(
            ["readelf", "-V", str(obj)],
            check=True,
            capture_output=True,
            text=True,
            timeout=300,
        ).stdout
        versions.update(
            tuple(int(n) for n in v.split("."))
            for v in re.findall(r"GLIBC_(\d+(?:\.\d+)+)", verinfo)
        )
    newest = ".".join(map(str, max(versions))) if versions else ""
    return sorted(libs - LIBC_FAMILY), newest


def elf_problems(external: list[str], glibc_max: str) -> list[str]:
    """교차 컴파일 결과가 manylinux_2_28 을 벗어나는 사유 목록."""
    problems = [f"외부 공유 라이브러리: {lib}" for lib in external]
    limit = tuple(int(n) for n in CROSS_GLIBC.split("."))
    if glibc_max and tuple(int(n) for n in glibc_max.split(".")) > limit:
        problems.append(f"요구 glibc {glibc_max} > {CROSS_GLIBC}")
    return problems


def scrub_dist_info(root: Path, dist_name: str, removed: list[str]) -> list[str]:
    """METADATA 본문 제거, direct_url.json 삭제, RECORD 정리 후 바꾼 파일 목록 반환."""
    normalized = dist_name.replace("-", "_")
    infos = list(root.glob(f"{normalized}-*.dist-info"))
    if len(infos) != 1:
        raise RuntimeError(f"dist-info 찾기 실패: {normalized} 후보 {len(infos)}개")
    info = infos[0]
    changed: list[str] = []

    # newline="\n": Windows 에서도 LF 유지(wheel 내용이 OS 마다 달라지지 않게)
    metadata = info / "METADATA"
    header, _, _body = metadata.read_text(encoding="utf-8").partition("\n\n")
    metadata.write_text(header + "\n", encoding="utf-8", newline="\n")
    changed.append(metadata.name)

    # git 의존성 설치가 남기는 출처 기록(비공개 저장소 주소·커밋 SHA)
    direct_url = info / "direct_url.json"
    drop = set(removed)
    if direct_url.exists():
        direct_url.unlink()
        changed.append(direct_url.name)
        drop.add(direct_url.relative_to(root).as_posix())

    record = info / "RECORD"
    if record.exists():
        lines = record.read_text(encoding="utf-8").splitlines()
        kept = [line for line in lines if line.split(",", 1)[0] not in drop]
        kept = [line for line in kept if not line.split(",", 1)[0].endswith(SOURCE_SUFFIXES)]
        record.write_text("\n".join(kept) + "\n", encoding="utf-8", newline="\n")
        changed.append(record.name)
    return changed


def leftover_files(package_dir: Path) -> list[str]:
    """남은 소스 흔적(.py·.c·.pyc·.pyi)과 빌드 부산물(.pdb·.lib 등) 목록."""
    suffixes = SOURCE_SUFFIXES + BUILD_ARTIFACT_SUFFIXES
    return [
        p.relative_to(package_dir.parent).as_posix()
        for p in sorted(package_dir.rglob("*"))
        if p.is_file() and p.suffix in suffixes
    ]


def build_parser() -> argparse.ArgumentParser:
    """명령행 인자 정의."""
    parser = argparse.ArgumentParser(
        description="패키지 폴더를 Cython 확장 모듈로 컴파일하고 소스 흔적 제거",
        epilog=(
            "예(이미지): CFLAGS='-g0 -O2' python compile_package.py "
            "--root /opt/venv/lib/python3.15/site-packages "
            "--package my_app --dist my-app "
            "--package e4cli --dist e4cli -j 4\n"
            "예(펼친 wheel): python compile_package.py --root build/my_app-0.4.0 "
            "--package my_app --dist my-app\n"
            "종료 코드: 0 성공, 1 실패, 2 사용법 오류"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--root",
        "--site-packages",
        dest="root",
        required=True,
        type=Path,
        help="패키지 폴더와 dist-info 가 있는 루트(site-packages 또는 펼친 wheel 폴더)",
    )
    parser.add_argument(
        "--package",
        required=True,
        action="append",
        help="패키지(import) 이름, 반복 가능",
    )
    parser.add_argument(
        "--dist",
        required=True,
        action="append",
        help="배포(dist) 이름(dist-info 찾기용), --package 와 같은 순서로 반복",
    )
    parser.add_argument("-j", "--jobs", type=int, default=4, help="병렬 빌드 수(기본 4)")
    parser.add_argument(
        "--arch",
        choices=sorted({host_arch(), *PBS_ARCHIVES}),
        help="대상 CPU(기본: 호스트). 호스트와 다르면 zig cc 로 교차 컴파일(ziglang 필요)",
    )
    return parser


def compile_one(
    root: Path, package: str, dist: str, jobs: int, arch: str | None = None
) -> dict[str, object]:
    """패키지 하나: 컴파일 → 소스 삭제 → strip → dist-info 정리 → 남은 파일·바이너리 검사.

    ``arch``: 대상 CPU(``None`` 은 호스트). 호스트와 다르면 zig cc 교차 컴파일.
    """
    package_dir = root / package
    sources, dropped = find_sources(package_dir)
    probes = docstring_probes(sources)
    log.info(
        "%s 컴파일 대상 %d개, 컴파일 없이 삭제 %d개(%s)",
        package,
        len(sources),
        len(dropped),
        arch or "호스트",
    )
    build_extensions(sources, root, jobs, arch)
    removed = remove_sources(package_dir)
    objects = find_extensions(package_dir, extension_suffixes(arch))
    if len(objects) != len(sources):
        raise RuntimeError(
            f"{package} 확장 모듈 수 불일치: 확장 모듈 {len(objects)}개, 소스 {len(sources)}개"
        )
    if needs_strip() and not is_cross(arch):
        strip_objects(objects)
    changed = scrub_dist_info(root, dist, removed)
    external: list[str] = []
    glibc_max = ""
    if needs_strip():
        external, glibc_max = elf_requirements(objects)
    return {
        "package": package,
        "compiled": len(sources),
        "dropped": [p.name for p in dropped],
        "objects": [p.name for p in objects],
        "arch": arch or host_arch(),
        "stripped": needs_strip(),
        "unstripped": unstripped_objects(objects) if needs_strip() else [],
        "external_libs": external,
        "glibc_max": glibc_max,
        # 호스트 빌드는 컨테이너 밖에서 새 glibc 를 요구하므로 보고만, 교차 컴파일만 실패
        "elf_problems": elf_problems(external, glibc_max) if is_cross(arch) else [],
        "dist_info_changed": changed,
        "leftovers": leftover_files(package_dir),
        "docstring_hits": find_binary_hits(objects, probes),
        "path_hits": find_binary_hits(objects, [str(root), root.as_posix()]),
    }


def result_ok(result: dict[str, object]) -> bool:
    """남은 소스·부산물·심볼 테이블·docstring·절대 경로가 모두 없으면 성공."""
    keys = ("leftovers", "unstripped", "elf_problems", "docstring_hits", "path_hits")
    return not any(result.get(key) for key in keys)


def compile_packages(
    root: Path, pairs: list[tuple[str, str]], jobs: int, arch: str | None = None
) -> list[dict[str, object]]:
    """패키지마다 compile_one 실행(패키지 안은 이미 병렬이라 패키지 사이는 순차)."""
    return [compile_one(root, package, dist, jobs, arch) for package, dist in pairs]


def main(argv: list[str] | None = None) -> int:
    """패키지마다 컴파일·정리 후 결과 JSON 출력."""
    args = build_parser().parse_args(argv)
    if args.jobs < 1:
        print("--jobs 는 1 이상", file=sys.stderr)
        return 2
    if len(args.package) != len(args.dist):
        print(
            "--package 와 --dist 개수 불일치: 같은 수로 짝지어 지정 필요",
            file=sys.stderr,
        )
        return 2
    root = args.root.resolve()
    for package in args.package:
        init = root / package / "__init__.py"
        if not init.is_file():
            print(f"패키지 폴더 확인 실패: {init} 없음", file=sys.stderr)
            return 2

    try:
        results = compile_packages(
            root, list(zip(args.package, args.dist, strict=True)), args.jobs, args.arch
        )
    except (RuntimeError, subprocess.CalledProcessError, OSError) as exc:
        log.error("패키지 컴파일 실패: %s", exc)
        return 1

    ok = all(result_ok(r) for r in results)
    json.dump({"ok": ok, "packages": results}, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0 if ok else 1


def _utf8_streams() -> None:
    """표준 스트림과 자식 파이썬 출력 UTF-8 고정(로캘 기본 인코딩 의존 방지)."""
    os.environ["PYTHONIOENCODING"] = "utf-8"
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    _utf8_streams()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
    sys.exit(main())
