#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
fail() { echo "$*" >&2; exit 1; }
[[ $(git branch --show-current) == main ]] || fail "Switch to main first."
[[ -z $(git status --porcelain) ]] || fail "Commit or stash local changes first."
patch=$PWD/bootstrap/ads1118.patch
[[ -f $patch ]] || fail "No staged import patch found."
git var GIT_AUTHOR_IDENT >/dev/null
git var GIT_COMMITTER_IDENT >/dev/null
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
base=c9559fa04ec6b11fb1a9a1610903546319fcf310
git init -q --bare --object-format=sha1 "$tmp/source"
git -C "$tmp/source" fetch --no-tags https://github.com/Klipper3d/klipper.git refs/tags/v0.14.0:refs/heads/klipper-release
[[ $(git -C "$tmp/source" rev-parse 'klipper-release^{commit}') == "$base" ]] || fail "Unexpected v0.14.0 commit."
format=$(git rev-parse --show-object-format)
git init -q --object-format="$format" "$tmp/port"
git -C "$tmp/source" fast-export refs/heads/klipper-release | git -C "$tmp/port" fast-import --quiet
git -C "$tmp/port" switch -q -c powerspec-port klipper-release
git -C "$tmp/port" apply --check "$patch"
git -C "$tmp/port" apply --index "$patch"
git -C "$tmp/port" -c user.name="$(git config user.name)" -c user.email="$(git config user.email)" commit -qm "Port dockterj ADS1118 support (5358673) to Klipper v0.14.0 ($base)"
git fetch --no-tags "$tmp/port" refs/heads/powerspec-port
git merge --no-ff --no-commit --allow-unrelated-histories FETCH_HEAD
git rm -- bootstrap/ads1118.patch
git commit -m "Import Klipper v0.14.0 with dual ADS1118 support"
echo "Import complete locally. Run git push origin main to publish."
