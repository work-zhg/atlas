#!/usr/bin/env bash
# 构建、部署用的命令行工具：版本和校验值固定在这里，本机、流水线、服务器用的是同一份。
#
#   scripts/tool.sh helm     没有就下载、核对校验值，打印它在哪里
#   "$(scripts/tool.sh helm)" version
#
# ★ 不用「装最新版」，也不用别人写好的 GitHub Action：2026 年 3 月 Trivy 的 Action 和安装脚本的标签都被人改成过
#   偷密钥的版本（GHSA-69fq-xp46-6x23）。换版本：改下面的版本号和校验值，校验值从官方的发布页取。
# ★ 已经下载过的每次也重新核对。
set -euo pipefail

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64) platform=linux-amd64 ;;
  Darwin-arm64) platform=darwin-arm64 ;;
  *) echo "没有登记这个平台的校验值：$(uname -s)-$(uname -m)" >&2; exit 1 ;;
esac

case "${1:-}" in
  helm) # 部署模板
    version=3.22.2
    case $platform in
      linux-amd64) sha=ceb5ab7ba9f8e973a79c23fe68b5932dbf4f943cb2de0679aaf54e68794a9ffd ;;
      darwin-arm64) sha=b27f240a5dd58a5a13173b90427fcd6a231f99dc8f3a5ae0246bac3766d0f189 ;;
    esac
    url="https://get.helm.sh/helm-v${version}-${platform}.tar.gz" inside="${platform}/helm" ;;
  trivy) # 扫漏洞、列成分清单
    version=0.76.2
    case $platform in
      linux-amd64) sha=bc0fc726e017b8927a62b2d3531d7a84ee01769daf5c99ed866dced54089fdbf name=Linux-64bit ;;
      darwin-arm64) sha=ae7ea358326960406b703c77b2ac490190797d80b306b5b50c2a27221da0a5b8 name=macOS-ARM64 ;;
    esac
    url="https://github.com/aquasecurity/trivy/releases/download/v${version}/trivy_${version}_${name}.tar.gz" inside=trivy ;;
  cosign) # 签名、验签
    version=3.1.6
    case $platform in
      linux-amd64) sha=318a99ade4156a0c4113aa983b46c0a0830fa7896a096c63121ee47b610a94c6 ;;
      darwin-arm64) sha=0ce6045c42e9f21427b3a8b70d54b130ca35cdd88a38358cc303fc6fec7366ba ;;
    esac
    url="https://github.com/sigstore/cosign/releases/download/v${version}/cosign-${platform}" inside="" ;;
  uv) # 跑部署命令（scripts/release.py）；服务器上没有装它
    version=0.12.4
    case $platform in
      linux-amd64) sha=c8c60f47e6f88d18dbf6f33d7279fb1fbf7ae76631768152cf5578c3d65729b4 name=x86_64-unknown-linux-gnu ;;
      darwin-arm64) sha=99a913b606194867b43086404412c1afe079547fee72ecfb6af7e7b0dd54b0c6 name=aarch64-apple-darwin ;;
    esac
    url="https://github.com/astral-sh/uv/releases/download/${version}/uv-${name}.tar.gz" inside="uv-${name}/uv" ;;
  *) echo "用法：scripts/tool.sh helm | trivy | cosign | uv" >&2; exit 1 ;;
esac

check() { # check <文件>：校验值对不对
  if command -v sha256sum >/dev/null; then echo "$sha  $1" | sha256sum -c --status -
  else echo "$sha  $1" | shasum -a 256 -c --status -; fi
}

folder="${XDG_CACHE_HOME:-$HOME/.cache}/atlas/tools/$1-$version"
download="$folder/download"
if ! { [ -f "$download" ] && check "$download"; }; then
  mkdir -p "$folder"
  part="$(mktemp "$folder/part.XXXXXX")"
  trap 'rm -f "$part"' EXIT
  curl -fsSL --retry 3 -o "$part" "$url"
  check "$part" || { echo "$url 的校验值不对，不用它" >&2; exit 1; }
  chmod 0755 "$part"
  mv "$part" "$download"
  rm -f "$folder/$1"
fi
if [ -z "$inside" ]; then
  echo "$download"
else
  [ -x "$folder/$1" ] || { tar -xzf "$download" -O "$inside" > "$folder/$1.part.$$"
    chmod 0755 "$folder/$1.part.$$"; mv "$folder/$1.part.$$" "$folder/$1"; }
  echo "$folder/$1"
fi
