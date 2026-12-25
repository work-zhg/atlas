#!/bin/sh
set -eu

WEBSOCKETS_VERSION="${WEBSOCKETS_VERSION:-15.0.1}"
PILLOW_VERSION="${PILLOW_VERSION:-11.3.0}"
PLAYWRIGHT_CLI_VERSION="${PLAYWRIGHT_CLI_VERSION:-0.1.24}"
SRC="${BROWSERD_SRC:-/tmp/browserd}"

case "${1:-all}" in
  system)
    apt-get update
    apt-get install -y --no-install-recommends \
        chromium \
        fonts-noto-cjk fonts-noto-color-emoji \
        xvfb x11vnc websockify xclip xdotool \
        ca-certificates
    rm -rf /var/lib/apt/lists/*
    ;;
  tools)
    PIP_USER=0 PIP_BREAK_SYSTEM_PACKAGES=1 python3 -m pip install --retries 10 --timeout 120 \
        "websockets==${WEBSOCKETS_VERSION}" "pillow==${PILLOW_VERSION}"
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 NPM_CONFIG_PREFIX=/usr/local \
        npm install --global --no-audit --no-fund "@playwright/cli@${PLAYWRIGHT_CLI_VERSION}"
    npm cache clean --force >/dev/null 2>&1 || true
    ;;
  browserd)
    PIP_USER=0 PIP_BREAK_SYSTEM_PACKAGES=1 python3 -m pip install --no-deps --no-cache-dir "$SRC"
    rm -rf "$SRC"
    command -v atlas-browserd browser playwright-cli Xvfb x11vnc websockify xclip xdotool chromium
    chromium --version
    python3 -c "from PIL import features; assert features.check('xcb'), 'Pillow 没有 XCB：截不了屏'"
    ;;
  *)
    echo "用法：install.sh system | tools | browserd" >&2
    exit 2
    ;;
esac
