#!/usr/bin/env bash
set -euo pipefail

usage="用法（在自己的电脑上跑，先按 README.md 准备好 ITEST_CONFIG 指向的配置）：
  run.sh setup                       装依赖，浏览器用本机的 Chrome
  run.sh open  <标签> <企业代码> <管理员叫什么> <企业名> <能用的应用编码，逗号分隔>
  run.sh test  <产品目录> [标签] …    跑用例，后面的参数原样给 pytest，例如 page -k run_p01
  run.sh close <标签>                关掉临时企业
  run.sh hire  <账号开头>            在平台企业里建运营员、值班员、密钥编辑员、审计员
  run.sh dismiss                     停用上面建的账号"

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
venv="${ITEST_VENV:-$HOME/.cache/atlas-itest/venv}"
export PYTHONDONTWRITEBYTECODE=1

case "${1:-}" in
  setup)
    python3 -m venv "$venv"
    "$venv/bin/pip" install -q -r "$here/requirements.txt"
    ;;
  open | close | hire | dismiss)
    PYTHONPATH="$here" exec "$venv/bin/python" -m atlas_itest "$@"
    ;;
  test)
    product="${2:?$usage}"
    shift 2
    case "${1:-}" in
      page* | api* | load* | -* | "") ;;
      *) export ITEST_COMPANY="$1"; shift ;;
    esac
    cd "$root/$product/itest/tests"
    exec "$venv/bin/python" -m pytest --import-mode=importlib "$@"
    ;;
  *) echo "$usage" >&2; exit 2 ;;
esac
