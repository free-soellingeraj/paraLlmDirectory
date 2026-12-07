#!/bin/bash
# Regression suite for Ctrl+b c (tmux-new-branch.sh): which remote a project
# is cloned from. Every path used to hard-code "origin", so a repo whose only
# remote had another name (matterboard-secure's is "secure") could not get a
# session at all: New and Attach both stopped at "No remote 'origin' found".
#
# Runs in a scratch directory against local bare repos: no network, no tmux.
# Run: bash tests/test-new-branch-remote.sh   (macOS /bin/bash 3.2 is the target)

set -u
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tmux-new-branch.sh"
fn() { sed -n "/^$1() {/,/^}$/p" "$SRC"; }
load() { local f; for f in "$@"; do eval "$(fn "$f")" || { echo "could not load $f"; exit 1; }; done; }
load clone_remote clone_url select_remote_branch

SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/newbranch-test.XXXXXX")"
trap 'rm -rf "$SCRATCH"' EXIT
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
g() { git "$@" >/dev/null 2>&1; }

PASS=0; FAIL=0
expect() {  # expect "<got>" "<want>" "<what>"
    if [[ "$1" == "$2" ]]; then PASS=$((PASS + 1)); echo "  PASS  $3"
    else FAIL=$((FAIL + 1)); echo "  FAIL  $3"; echo "        got:  $1"; echo "        want: $2"; fi
}

# A "server" with three branches.
SERVER="$SCRATCH/server.git"
g init -q --bare -b main "$SERVER"
g init -q -b main "$SCRATCH/seed"
g -C "$SCRATCH/seed" commit -q --allow-empty -m init
g -C "$SCRATCH/seed" remote add origin "$SERVER"
g -C "$SCRATCH/seed" push -q origin main main:feature/x main:fix-y
g -C "$SERVER" symbolic-ref HEAD refs/heads/main

echo
echo "clone_remote: which remote to clone from"
g clone -q "$SERVER" "$SCRATCH/plain"
expect "$(clone_remote "$SCRATCH/plain")" "origin" "a normal repo -> origin"

g clone -q -o secure "$SERVER" "$SCRATCH/secure"
expect "$(clone_remote "$SCRATCH/secure")" "secure" \
    "its only remote is 'secure' (matterboard-secure) -> secure"
expect "$(clone_url "$SCRATCH/secure")" "$SERVER" "...and its URL is what gets cloned"

g clone -q -o a "$SERVER" "$SCRATCH/two"
g -C "$SCRATCH/two" remote add b "$SERVER"
g -C "$SCRATCH/two" fetch -q b
g -C "$SCRATCH/two" checkout -q -B main --track b/main
expect "$(clone_remote "$SCRATCH/two")" "b" "two remotes -> the one the branch tracks"

g -C "$SCRATCH/two" branch --unset-upstream
out="$(clone_remote "$SCRATCH/two")"; rc=$?
expect "$rc:$out" "1:" "two remotes, branch tracks neither -> no guess"
out="$(clone_url "$SCRATCH/two")"; rc=$?
expect "$rc" "1" "...clone_url fails"
[[ "$out" == *"several remotes (a b)"* ]] && ok=named || ok="$out"
expect "$ok" "named" "...and the message names the remotes"

g -C "$SCRATCH/two" remote add origin "$SERVER"
g -C "$SCRATCH/two" branch --set-upstream-to=b/main
expect "$(clone_remote "$SCRATCH/two")" "origin" \
    "origin still wins when there is one (the old behaviour is unchanged)"

g -C "$SCRATCH/secure" checkout -q --detach
expect "$(clone_remote "$SCRATCH/secure")" "secure" "a detached HEAD falls back to the only remote"
g -C "$SCRATCH/secure" checkout -q main

g init -q -b main "$SCRATCH/none"
out="$(clone_url "$SCRATCH/none")"; rc=$?
[[ "$rc" == 1 && "$out" == *"no git remote"* ]] && ok=refused || ok="$rc:$out"
expect "$ok" "refused" "no remote at all -> refused, and says so"

echo
echo "select_remote_branch: Attach lists the right remote's branches"
fzf() { cat; }                       # the picker just echoes the list
ENVS_DIR="$SCRATCH/envs"; mkdir -p "$ENVS_DIR/secure-fix-y"
got="$(select_remote_branch "$SCRATCH/secure" secure | tr '\n' ',')"
expect "$got" "← Back,feature/x,main," \
    "no 'secure/' prefix, no HEAD, and an already-cloned branch is left out"
got="$(select_remote_branch "$SCRATCH/plain" plain | tr '\n' ',')"
expect "$got" "← Back,feature/x,fix-y,main," "an origin repo lists as before"

echo
echo "the clone itself"
url="$(clone_url "$SCRATCH/secure")"
g clone -q "$url" "$SCRATCH/env/secure" && g -C "$SCRATCH/env/secure" checkout -q feature/x
expect "$(git -C "$SCRATCH/env/secure" rev-parse --abbrev-ref HEAD 2>&1)" "feature/x" \
    "a 'secure' project clones, and an attached branch checks out"

echo
echo "-----------------------------------------"
echo "passed $PASS   failed $FAIL"
(( FAIL == 0 ))
