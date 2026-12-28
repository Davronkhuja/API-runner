#!/usr/bin/env bash
# Vizual regressiya, macOS baseline'larisiz: bazaviy commit ekranlari SHU mashinada chiziladi va joriy holat ular bilan solishtiriladi
# (commit qilingan baseline'lar muallif Mac'ida olingan — boshqa mashinada shriftlar boshqacha chiziladi).
# Ishlatish: tools/visual_check.sh [bazaviy-commit]        (sukut: origin/master bilan umumiy ajdod)
# Baseline'i shu o'zgarishda yangilangan ekranlar (ataylab dizayn o'zgarishi) solishtirilmaydi, ro'yxati chiqariladi.
set -euo pipefail
cd "$(dirname "$0")/.."
py="${PYTHON:-python3}"
base="${1:-$(git merge-base origin/master HEAD)}"
base="$(git rev-parse --verify "$base^{commit}")"
tmp="$(mktemp -d)"
trap 'git worktree remove --force "$tmp/base" 2>/dev/null || true; rm -rf "$tmp"' EXIT

changed="$(git diff --name-only "$base" -- docs/screenshots/baseline | sed -n 's#.*/\([^/]*\)\.png$#\1#p' | sort -u | paste -sd, -)"
echo "Bazaviy commit: $base"
echo "Baseline'i yangilangan, solishtirilmaydigan ekranlar: ${changed:-(bitta ham emas)}"

git worktree add -q --detach "$tmp/base" "$base"
(cd "$tmp/base" && UPDATE_BASELINE=1 "$py" -m pytest -q -p no:cacheprovider tests/e2e/test_visual_regression.py)
BASELINE_DIR="$tmp/base/docs/screenshots/baseline" BASELINE_CHANGED="$changed" "$py" -m pytest -q -p no:cacheprovider tests/e2e/test_visual_regression.py
