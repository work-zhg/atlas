#!/bin/sh
set -eu

DOCX_VERSION="${DOCX_VERSION:-1.2.0}"
OPENPYXL_VERSION="${OPENPYXL_VERSION:-3.1.5}"
PPTX_VERSION="${PPTX_VERSION:-1.0.2}"

apt-get update
apt-get install -y --no-install-recommends \
    git-lfs \
    libreoffice-writer-nogui libreoffice-calc-nogui libreoffice-impress-nogui \
    fonts-noto-cjk poppler-utils
rm -rf /var/lib/apt/lists/*
git lfs install --system

PIP_USER=0 PIP_BREAK_SYSTEM_PACKAGES=1 python3 -m pip install --no-cache-dir --retries 10 --timeout 120 \
    "python-docx==${DOCX_VERSION}" "openpyxl==${OPENPYXL_VERSION}" "python-pptx==${PPTX_VERSION}" pillow

command -v git-lfs soffice pdftoppm
python3 -c "import docx, openpyxl, pptx"
