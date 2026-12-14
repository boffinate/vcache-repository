#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
# shellcheck source=lib.sh
source "$SCRIPT_DIR/lib.sh"

[[ $# -eq 1 ]] || die "usage: $0 <validated-stage>"
STAGE=$(CDPATH= cd -- "$1" && pwd)
stage_route "$STAGE"
[[ $FORMAT == rpm ]] || die "source tag is not an RPM target"
need rpm; need rpmkeys; need rpmsign; need createrepo_c; need sha256sum
check_public_url
"$SCRIPT_DIR/fetch-release.sh" --verify "$STAGE" >/dev/null

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
PURGE_LIST="$TMP/purge-urls"
: >"$PURGE_LIST"
TREE="$TMP/tree"
RPMDB="$TMP/rpmdb"
mkdir -p "$TREE/Packages" "$RPMDB"

verify_rpm_signature() {
  local package=$1 output
  output=$(LC_ALL=C rpmkeys --dbpath "$RPMDB" --checksig --verbose "$package") || die "RPM signature is invalid: ${package##*/}"
  grep -Eq 'Signature.*: OK$' <<<"$output" || die "RPM has no verified OpenPGP signature: ${package##*/}"
}

gpg_setup "$TMP/gnupg"
verify_public_key "$ROOT/keys/vcache-archive-keyring.asc"
rpm --dbpath "$RPMDB" --import "$ROOT/keys/vcache-archive-keyring.asc"
PREFIX="vinyl-cache/rpm/$FAMILY/$TARGET"
ARCHIVE="$PREFIX/releases/$RELEASE_ID"
REUSE_PREFIXES=("$ARCHIVE")
producer=$(PUBLISH_MODE=$PUBLISH_MODE python3 "$ROOT/tools/release.py" producer --tag "$(<"$STAGE/.source-tag")")
IFS=$'\t' read -r _ pin <<<"$producer"
# A retained legacy RPM can have different build metadata from the pinned producer asset.
if [[ -z $pin ]]; then
  REUSE_PREFIXES+=("$PREFIX")
fi
r2_setup
if [[ $PUBLISH_MODE == current ]]; then
  check_current_release "$PREFIX" Packages "$TMP"
fi
r2_public_key_once "$ROOT/keys/vcache-archive-keyring.asc" "vinyl-cache/vcache-archive-keyring.asc"
reserve_archive "$ARCHIVE" "$STAGE/SHA256SUMS"

prepare_rpm() {
  local source=$1 base=${1##*/} destination object_key prefix source_meta existing_meta
  local identity='%{NEVRA}\t%{SHA256HEADER}\t%{PAYLOADDIGEST}\n'
  destination="$TREE/Packages/$base"
  source_meta=$(rpm -qp --qf "$identity" "$source")
  # Reuse the archive signature on retries and keep an existing default RPM's bytes when seeding its archive.
  for prefix in "${REUSE_PREFIXES[@]}"; do
    object_key="$prefix/Packages/$base"
    if r2_exists "$object_key"; then
      r2_get "$destination" "$object_key"
      existing_meta=$(rpm -qp --qf "$identity" "$destination") || die "existing RPM object is unreadable: $object_key"
      [[ $existing_meta == "$source_meta" ]] || die "immutable RPM collision at $object_key; bump package_revision"
      verify_rpm_signature "$destination"
      return
    else
      [[ $? == 1 ]] || die "could not check immutable RPM object: $object_key"
    fi
  done
  cp "$source" "$destination"
  rpmsign --define "_gpg_name $REPOSITORY_GPG_FINGERPRINT" --addsign "$destination" >/dev/null
  verify_rpm_signature "$destination"
}

shopt -s nullglob
packages=("$STAGE"/*.rpm)
(( ${#packages[@]} > 0 )) || die "no RPM packages in stage"
for package in "${packages[@]}"; do
  prepare_rpm "$package"
done

# GitHub may rewrite release asset basenames, so the package table uses the embedded version.
{
  for package in "${packages[@]}"; do
    printf '%s\t' "${package##*/}"
    rpm -qp --qf '%{NAME}\t%{VERSION}\t%{RELEASE}\t%{ARCH}\n' "$package"
  done
} | LC_ALL=C sort >"$TMP/rpm-packages.tsv"

createrepo_c "$TREE" >/dev/null
gpg --batch --armor --detach-sign --local-user "$REPOSITORY_GPG_FINGERPRINT" --output "$TREE/repodata/repomd.xml.asc" "$TREE/repodata/repomd.xml"
gpg --batch --verify "$TREE/repodata/repomd.xml.asc" "$TREE/repodata/repomd.xml" >/dev/null

# index.html is reserved for the generated site, so a repository tree that
# contained one would have its listing page silently replaced by package data.
[[ -z $(find "$TREE" -name index.html -print -quit) ]] || die "generated tree contains a reserved index.html"

publish_rpm() {
  local prefix=$1 config_prefix=$2 path=$3 name=$4 signed
  local client="$TMP/vcache-$FAMILY.repo"
  cat >"$client" <<EOF
[vcache-$FAMILY]
name=$name
baseurl=${REPOSITORY_PUBLIC_URL%/}/$path
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=${REPOSITORY_PUBLIC_URL%/}/vcache-archive-keyring.asc
sslverify=1
EOF
  # Drain RPM output: an early grep exit can make pipefail misclassify a present engine.
  if [[ $FAMILY == varnish ]] && ! rpm -qp --qf '%{NAME}\n' "$STAGE"/*.rpm | grep -x varnish >/dev/null; then
    cat >>"$client" <<'EOF'

[varnish]
name=Official Varnish
baseurl=https://packages.varnish-software.com/varnish/el/$releasever/$basearch
repo_gpgcheck=1
enabled=1
gpgcheck=0
gpgkey=https://packages.varnish-software.com/varnish/varnish.pub.asc
sslverify=1
EOF
  fi
  for signed in "$TREE/Packages/"*.rpm; do
    r2_package_once "$signed" "$prefix/Packages/${signed##*/}" "$(sha256_file "$signed")"
  done
  if [[ $prefix == "$ARCHIVE" ]]; then
    r2_put "$TMP/rpm-packages.tsv" "$prefix/rpm-packages.tsv" "text/tab-separated-values" "$CACHE_METADATA"
  fi
  upload_tree "$TREE/repodata" "$prefix/repodata" "repomd.xml" "repomd.xml.asc"
  r2_put "$TREE/repodata/repomd.xml" "$prefix/repodata/repomd.xml" "application/xml" "$CACHE_METADATA"
  r2_put "$TREE/repodata/repomd.xml.asc" "$prefix/repodata/repomd.xml.asc" "application/pgp-signature" "$CACHE_METADATA"
  r2_put "$client" "$config_prefix/vcache-$FAMILY.repo" "text/plain" "$CACHE_METADATA"
}

publish_rpm "$ARCHIVE" "$ARCHIVE" "${ARCHIVE#vinyl-cache/}" "$FAMILY $RELEASE_ID packages from vcache-packaging"
if [[ $PUBLISH_MODE == current ]]; then
  target_pattern=${TARGET%-"$ARCH"}'-$basearch'
  publish_rpm "$PREFIX" "vinyl-cache/rpm/$FAMILY" "rpm/$FAMILY/$target_pattern" "Current $FAMILY packages from vcache-packaging"
  record_current_release "$PREFIX" "$TMP/current-release"
fi
purge_flush
