#!/usr/bin/env bash
# Fail when files that users get changed since <base> and the plugin version did not:
# installed copies update only on a new version.
set -euo pipefail

base="$1"
manifest=.claude-plugin/plugin.json
changed="$(git diff --name-only "$base" HEAD -- bin hooks SKILL.md .claude-plugin ':!hooks/*.test.tsx')"
[ -n "$changed" ] || exit 0

old="$(git show "$base:$manifest" | jq -r .version)"
new="$(jq -r .version "$manifest")"
if [ "$old" = "$new" ]; then
  echo "version in $manifest is still $new, but these files changed:" >&2
  echo "$changed" >&2
  exit 1
fi
