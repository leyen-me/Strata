#!/usr/bin/env bash
# What an update from upstream would touch, before anything is changed.
#
#   bash .opencode/skills/strata-upstream-sync/scripts/update-report.sh [upstream-ref]
#
# Prints: local-only commits, how far behind, the files they touch, and how much
# upstream changed in those same files (which predicts the conflicts).
set -u

upstream=${1:-upstream/main}

if ! git rev-parse --git-dir >/dev/null 2>&1; then
    echo "not a git repository" >&2
    exit 1
fi
if ! git rev-parse --verify -q "$upstream" >/dev/null; then
    echo "no such ref: $upstream (run 'git fetch upstream --tags' first)" >&2
    exit 1
fi

base=$(git merge-base HEAD "$upstream")
counts=$(git rev-list --left-right --count "HEAD...$upstream")
behind=$(echo "$counts" | awk '{print $2}')
ahead=$(echo "$counts" | awk '{print $1}')

echo "== 位置 =="
echo "HEAD      : $(git log -1 --format='%h %s' HEAD)"
echo "upstream  : $(git log -1 --format='%h %s' "$upstream")"
echo "共同祖先  : $(git log -1 --format='%h %s' "$base")"
echo "本地独有  : $ahead 个提交"
echo "落后上游  : $behind 个提交"
echo "未提交改动: $(git status --porcelain | wc -l) 项"

echo
echo "== 本地独有提交 =="
if [ "$ahead" -eq 0 ]; then
    echo "(无：没有本地定制，直接 git merge --ff-only $upstream)"
else
    git log --oneline --no-decorate "HEAD" --not "$upstream"
fi

if [ "$behind" -eq 0 ]; then
    echo
    echo "$upstream 没有比 HEAD 新的提交（它不比 HEAD 新，或者已经是同一个点）：没有要合并的东西。"
    echo "换一个更新的 ref 再试，例如: git fetch upstream && bash $0 upstream/main"
    exit 0
fi

own_files=$(git diff --no-renames --name-only "$base" HEAD)
echo
echo "== 本地改过的文件（$(echo "$own_files" | grep -c .) 个）=="
git diff --no-renames --stat "$base" HEAD | tail -1

echo
echo "== 上游在这些文件上的改动（冲突的可能来源）=="
overlap=$(git diff --no-renames --name-only "$base" "$upstream" -- $own_files)
if [ -z "$overlap" ]; then
    echo "(无重叠：rebase 大概率零冲突)"
else
    git diff --no-renames --stat "$base" "$upstream" -- $own_files
    echo
    echo "两边都改过的文件："
    for f in $overlap; do
        printf "  %-45s 上游 %s 行 | 本地 %s 行\n" "$f" \
            "$(git diff --no-renames --numstat "$base" "$upstream" -- "$f" | awk '{print $1+$2}')" \
            "$(git diff --no-renames --numstat "$base" HEAD -- "$f" | awk '{print $1+$2}')"
    done
fi

echo
echo "下一步:"
echo "  git fetch upstream --tags"
echo "  git tag -f backup-before-update-\$(date +%Y%m%d) main"
echo "  git worktree add /tmp/opencode/strata-update -b update-test main"
echo "  cd /tmp/opencode/strata-update && git rebase $upstream"
