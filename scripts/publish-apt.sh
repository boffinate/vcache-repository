#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
# shellcheck source=lib.sh
source "$SCRIPT_DIR/lib.sh"

[[ $# -eq 1 ]] || die "usage: $0 <validated-stage>"
STAGE=$(CDPATH= cd -- "$1" && pwd)
stage_route "$STAGE"
[[ $FORMAT == deb ]] || die "source tag is not a Debian target"
need reprepro; need dpkg-deb; need sha256sum; need cmp
check_public_url
"$SCRIPT_DIR/fetch-release.sh" --verify "$STAGE" >/dev/null

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
PURGE_LIST="$TMP/purge-urls"
: >"$PURGE_LIST"
TREE="$TMP/tree"
mkdir -p "$TREE/conf" "$TREE/dists" "$TREE/pool"
printf '%s\n' "Origin: vcache-packaging" "Label: vcache-$FAMILY" "Codename: stable" "Suite: stable" "Components: main" "Architectures: $ARCH" "SignWith: $REPOSITORY_GPG_FINGERPRINT" >"$TREE/conf/distributions"

gpg_setup "$TMP/gnupg"
verify_public_key "$ROOT/keys/vcache-archive-keyring.asc"

shopt -s nullglob
packages=("$STAGE"/*.deb)
(( ${#packages[@]} > 0 )) || die "no Debian packages in stage"
declare -A stage_package_by_digest
VARNISH_ENGINE_IN_STAGE=false
for package in "${packages[@]}"; do
  if [[ $FAMILY == varnish ]] && [[ $(dpkg-deb -f "$package" Package) == varnish ]]; then VARNISH_ENGINE_IN_STAGE=true; fi
  digest=$(sha256_file "$package")
  existing=${stage_package_by_digest[$digest]:-}
  if [[ -n $existing ]]; then
    cmp --silent "$existing" "$package" || die "validated stage has colliding package digests"
  else
    stage_package_by_digest[$digest]=$package
  fi
  reprepro -b "$TREE" includedeb stable "$package" >/dev/null
done

# index.html is reserved for the generated site, so a repository tree that
# contained one would have its listing page silently replaced by package data.
[[ -z $(find "$TREE" -name index.html -print -quit) ]] || die "generated tree contains a reserved index.html"

release="$TREE/dists/stable/Release"
inrelease="$TREE/dists/stable/InRelease"
release_sig="$TREE/dists/stable/Release.gpg"
[[ -s "$release" && -s "$inrelease" && -s "$release_sig" ]] || die "reprepro did not create all signed metadata"
gpg --batch --verify "$release_sig" "$release" >/dev/null
gpg --batch --verify "$inrelease" >/dev/null

pool_files=()
pool_digests=()
while IFS= read -r -d '' pool_file; do
  expected=$(sha256_file "$pool_file")
  source_file=${stage_package_by_digest[$expected]:-}
  [[ -n $source_file ]] || die "generated pool file does not match a validated stage package"
  cmp --silent "$source_file" "$pool_file" || die "generated pool file differs from its validated stage package"
  pool_files+=("$pool_file")
  pool_digests+=("$expected")
done < <(find "$TREE/pool" -type f -print0 | sort -z)
(( ${#pool_files[@]} == ${#packages[@]} )) || die "generated pool does not contain the complete validated package set"

publish_apt() {
  local prefix=$1 client="$TMP/vcache-$FAMILY.sources" i
  cat >"$client" <<EOF
Types: deb
URIs: ${REPOSITORY_PUBLIC_URL%/}/${prefix#vinyl-cache/}
Suites: stable
Components: main
Architectures: $ARCH
Signed-By: /etc/apt/keyrings/vcache-archive-keyring.asc
EOF
  if [[ $FAMILY == varnish && $VARNISH_ENGINE_IN_STAGE == false ]]; then
    . /etc/os-release
    [[ $TARGET == "$ID-$VERSION_ID-"* && -n ${VERSION_CODENAME:-} ]] || die "official repository target disagrees with the native publisher"
    upstream_distribution=$ID
    upstream_suite=$VERSION_CODENAME
    cat >>"$client" <<EOF

Types: deb
URIs: https://packages.varnish-software.com/varnish/$upstream_distribution
Suites: $upstream_suite
Components: main
Architectures: $ARCH
Signed-By: /etc/apt/keyrings/varnish.gpg
EOF
  fi
  for i in "${!pool_files[@]}"; do
    r2_package_once "${pool_files[$i]}" "$prefix/${pool_files[$i]#"$TREE"/}" "${pool_digests[$i]}"
  done
  upload_tree "$TREE/dists" "$prefix/dists" "stable/Release" "stable/Release.gpg" "stable/InRelease"
  r2_put "$release" "$prefix/dists/stable/Release" "application/octet-stream" "$CACHE_METADATA"
  r2_put "$release_sig" "$prefix/dists/stable/Release.gpg" "application/pgp-signature" "$CACHE_METADATA"
  r2_put "$inrelease" "$prefix/dists/stable/InRelease" "application/octet-stream" "$CACHE_METADATA"
  r2_put "$client" "$prefix/vcache-$FAMILY.sources" "text/plain" "$CACHE_METADATA"
}

PREFIX="vinyl-cache/apt/$FAMILY/$TARGET"
ARCHIVE="$PREFIX/releases/$RELEASE_ID"
r2_setup
if [[ $PUBLISH_MODE == current ]]; then
  check_current_release "$PREFIX" pool "$TMP"
fi
r2_public_key_once "$ROOT/keys/vcache-archive-keyring.asc" "vinyl-cache/vcache-archive-keyring.asc"
reserve_archive "$ARCHIVE" "$STAGE/SHA256SUMS"
publish_apt "$ARCHIVE"
if [[ $PUBLISH_MODE == current ]]; then
  publish_apt "$PREFIX"
  record_current_release "$PREFIX" "$TMP/current-release"
fi
purge_flush
