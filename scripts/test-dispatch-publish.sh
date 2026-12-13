#!/usr/bin/env bash
set -euo pipefail
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

fail() { echo "failed: $*" >&2; exit 1; }

mkdir "$TMP/bin"
cp "$ROOT/scripts/fixtures/gh-dispatch" "$TMP/bin/gh"
chmod +x "$TMP/bin/gh"

run() { PATH="$TMP/bin:$PATH" "$ROOT/scripts/dispatch-publish.sh" "$@"; }

output=$(run --release vinyl-42.3.7 --revision 2 --dry-run debian-13-amd64)
[[ $output == *'source_tag=vinyl-42.3.7-r2-debian-13-amd64'* ]] || fail "canonical tag was not dispatched"
[[ $output != *publish_mode=* ]] || fail "current dispatch overrode the workflow default"

output=$(run --archive-only --release vinyl-42.3.7 --revision 2 --dry-run debian-13-amd64)
[[ $output == *'source_tag=vinyl-42.3.7-r2-debian-13-amd64  publish_mode=archive'* ]] ||
  fail "immutable revisioned release could not be archived"
if FAKE_IMMUTABLE=false run --release vinyl-42.3.7 --revision 2 --dry-run debian-13-amd64 >/dev/null 2>&1; then
  fail "mutable producer release was accepted"
fi
if FAKE_IMMUTABLE=false run --archive-only --release vinyl-9.1.0 --revision 5 --dry-run debian-13-amd64 >/dev/null 2>&1; then
  fail "an unpinned revision could be archived from a mutable release"
fi
output=$(FAKE_IMMUTABLE=false run --archive-only --release vinyl-9.1.0 --revision 4 --dry-run debian-13-amd64 ubuntu-26.04-amd64)
[[ $output == *'source_tag=vinyl-9.1.0-r4-debian-13-amd64  publish_mode=archive'* ]] ||
  fail "pinned producer release could not be archived"
[[ $output == *'source_tag=vinyl-9.1.0-r4-ubuntu-26.04-amd64  publish_mode=archive'* ]] ||
  fail "another pinned target could not be archived in the same wave"
if PUBLISH_MODE=archive run --release vinyl-9.1.0 --revision 4 --dry-run debian-13-amd64 >/dev/null 2>&1; then
  fail "pinned release could be dispatched without --archive-only"
fi
if FAKE_DIGEST=wrong run --archive-only --release vinyl-9.1.0 --revision 4 --dry-run debian-13-amd64 >/dev/null 2>&1; then
  fail "pinned release with a different manifest digest was accepted"
fi
if FAKE_LIVE=false run --archive-only --release vinyl-9.1.0 --revision 4 --dry-run debian-13-amd64 >/dev/null 2>&1; then
  fail "nonpublic pinned release was accepted"
fi
if FAKE_MIXED=1 run --release vinyl-42.3.7 --revision 2 --dry-run debian-13-amd64 ubuntu-26.04-amd64 >/dev/null 2>&1; then
  fail "targets from different tag commits were accepted"
fi
if FAKE_MIXED=1 FAKE_IMMUTABLE=false run --archive-only --release vinyl-9.1.0 --revision 4 --dry-run debian-13-amd64 ubuntu-26.04-amd64 >/dev/null 2>&1; then
  fail "pinned targets from different tag commits were accepted"
fi
if run --release vinyl-42.3.7 --revision 02 --dry-run debian-13-amd64 >/dev/null 2>&1; then
  fail "non-canonical revision was accepted"
fi
if run --release vinyl-42.3.7 --dry-run debian-13-amd64 >/dev/null 2>&1; then
  fail "missing explicit revision was accepted"
fi
if run --site --archive-only --dry-run >/dev/null 2>&1; then
  fail "site dispatch accepted --archive-only"
fi

printf 'ok - dispatch release verification\n'
