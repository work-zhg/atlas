#!/usr/bin/env bash
# 按目录逐个跑全部测试：pyproject.toml 的 testpaths，每个目录一个 pytest 进程。
#
# 用法：  scripts/test-all.sh [--cov] [pytest 参数 …]
#
#   --cov   顺便记下跑到了哪些行（写进 .coverage，约慢一成），之后用 scripts/ratchet.py check coverage 比
#
# ★ 为什么不一次跑完：各服务的测试目录都叫 tests、没有 __init__.py，conftest.py 和同名的测试文件
#   （test_api.py、test_tenancy.py、test_jobs_api.py ……）在一个进程里会互相顶掉，收集阶段就报错。
#   分进程跑，每个目录只看得到自己的 conftest。
# ★ Agent 服务的测试会清表：DATABASE_URL 要指向 …/atlas_test（conftest 会拦开发库）；
#   其余服务的测试各自连写死的 *_test 库。
# ★ 一个目录失败不停，跑完再汇总，退出码非零。
# ★ 在 GitHub Actions 里，失败的用例名另写成 annotation：完整日志要有仓库权限才看得到，annotation 在运行页面和
#   check-runs 接口上直接能看。一个目录一条（一步最多显示 10 条）。
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# macOS 自带的 bash 3.2 没有 mapfile
dirs=()
while IFS= read -r dir; do
  [ -n "$dir" ] && dirs+=("$dir")
done < <(uv run python -c '
import tomllib
with open("pyproject.toml", "rb") as f:
    print("\n".join(tomllib.load(f)["tool"]["pytest"]["ini_options"]["testpaths"]))
')
[ "${#dirs[@]}" -gt 0 ] || { echo "pyproject.toml 里没有 testpaths" >&2; exit 2; }

cov=()
if [ "${1:-}" = "--cov" ]; then
  shift
  cov=(--cov --cov-report=)
fi

work="$(mktemp -d)"
log="$work/log"
trap 'rm -rf "$work"' EXIT

annotate() {  # $1 目录：把日志里失败的用例写成一条 annotation（换行写成 %0A，% 本身要转义）
  local text
  text="$(grep -E '^(FAILED|ERROR) ' "$log" | head -20 | cut -c1-400)"
  [ -n "$text" ] || text="$(tail -5 "$log")"
  text="${text//'%'/%25}"
  echo "::error title=$1::${text//$'\n'/%0A}"
}

failed=()
for i in "${!dirs[@]}"; do
  dir="${dirs[$i]}"
  # 每个目录各记一份，最后合起来
  export COVERAGE_FILE="$work/coverage.$i"
  echo "::group::${dir}"
  # pipefail 开着：管道的结果就是 pytest 的
  if ! uv run pytest -q ${cov[@]+"${cov[@]}"} "$dir" "$@" 2>&1 | tee "$log"; then
    failed+=("$dir")
    [ -z "${GITHUB_ACTIONS:-}" ] || annotate "$dir"
  fi
  echo "::endgroup::"
done

if [ "${#cov[@]}" -gt 0 ]; then
  COVERAGE_FILE=.coverage uv run coverage combine -q "$work"/coverage.* || exit 1
fi

if [ "${#failed[@]}" -gt 0 ]; then
  echo "失败的目录（${#failed[@]}/${#dirs[@]}）：" >&2
  printf '  %s\n' "${failed[@]}" >&2
  exit 1
fi
echo "全部通过（${#dirs[@]} 个目录）"
