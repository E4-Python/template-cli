#!/usr/bin/env bash
# wheel 시험 전 준비(build.toml 의 prepare): 의존 dist wheel 을 이 OS·CPU 용으로 공개 배포 저장소에서 받아 wheels/ 에 둠(토큰 없음).
# aarch64 시험 컨테이너 안에서는 uname -m 이 aarch64 라 linux-arm64 wheel 을 받는다.
# 환경 변수: RUNNER_OS(Windows·Linux), RELEASE_TAG, ALL_WHEELS_DIR
set -eu

if [ "$RUNNER_OS" = Windows ]; then plat=windows
elif [ "$(uname -m)" = aarch64 ]; then plat=linux-arm64
else plat=linux-x86_64; fi
python scripts/fetch_dist_wheels.py --platform "$plat" --out wheels
# --- 앱 고유: 추가 준비(예 test.toml 의 install_args 가 쓰는 파일) ---
# --- 앱 고유 끝 ---
