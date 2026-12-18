#!/usr/bin/env bash
# Every $SKILL_DIR/$SELF_DIR helper a shell script invokes must exist ON THE REF.
#
# WHY THIS EXISTS. Commit e06e9da shipped 16 call sites of
# skills/lcars-run/worktree-owner.py without committing the file. It was a NEW
# file, so it did not appear in the modified-file list the author reviewed, and
# the work was tested in a directory where the file happened to sit untracked on
# disk. Every test there resolved it; every clean checkout — including the live
# install and every factory worktree — could not, so no mission with a branch
# could start a single stage. A missing dependency of 16 call sites went green.
#
# The check is deliberately against `git ls-files`, NOT the filesystem: an
# untracked file present in the author's directory is exactly the failure mode.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
fail=0; checked=0
needed="$(grep -rhoE '\$(SKILL_DIR|SELF_DIR)/[A-Za-z0-9._-]+\.(py|sh|cjs)' skills/*/*.sh 2>/dev/null \
          | sed 's|.*/||' | sort -u)"
[ -n "$needed" ] || { printf 'FAIL  found no helper references at all — the scan is broken, not the tree\n'; exit 1; }
while read -r helper; do
  [ -n "$helper" ] || continue
  checked=$((checked + 1))
  if [ "$(git ls-files "skills/*/$helper" | wc -l | tr -d ' ')" -eq 0 ]; then
    printf 'FAIL  %s is invoked by a shell script but is on NO ref (untracked or never committed)\n' "$helper"
    printf '      callers:\n'
    grep -rn "$helper" skills/*/*.sh | sed 's/^/        /' | head -5
    fail=$((fail + 1))
  fi
done <<< "$needed"
if [ "$fail" -eq 0 ]; then
  printf 'PASS  all %s invoked helpers are committed on this ref\n' "$checked"
  exit 0
fi
printf '\n%s of %s invoked helpers are missing from the ref.\n' "$fail" "$checked"
printf 'A clean checkout cannot run them, even though your own directory can.\n'
printf 'Fix: git add the missing file(s) and commit them.\n'
exit 1
