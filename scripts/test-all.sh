#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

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

annotate() {
  local text
  text="$(grep -E '^(FAILED|ERROR) ' "$log" | head -20 | cut -c1-400)"
  [ -n "$text" ] || text="$(tail -5 "$log")"
  text="${text//'%'/%25}"
  echo "::error title=$1::${text//$'\n'/%0A}"
}

failed=()
for i in "${!dirs[@]}"; do
  dir="${dirs[$i]}"
  export COVERAGE_FILE="$work/coverage.$i"
  echo "::group::${dir}"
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
