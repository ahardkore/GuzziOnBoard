#!/bin/sh
# Rebuild the GuzziOnBoard clone that `/home/user/gob` refers to.
#
# That path lives outside the workspace, so it does not survive a sandbox
# reset. Everything needed is durable: the upstream repo (at the base commit)
# plus the patch in this directory, which is replay-verified to reproduce the
# exact tree.
#
# Usage: sh experiments/marelli/rebuild-gob.sh [target-dir]
set -eu
DIR="${1:-/tmp/gob}"
BASE=1370a0dc6abdeb14d1bcab07ab0755fabd849d01
PATCH="$(cd "$(dirname "$0")" && pwd)/guzzionboard-selector-15x-frames.patch"
rm -rf "$DIR"
git clone -q https://github.com/ahardkore/GuzziOnBoard.git "$DIR"
cd "$DIR"
git checkout -q -b arena/890f51b0-guzzionboard "$BASE"
git config user.name "Arena Agent"
git config user.email "agent@arena.ai"
git am "$PATCH"
echo "rebuilt $DIR at $(git rev-parse HEAD) tree $(git rev-parse HEAD^{tree})"
