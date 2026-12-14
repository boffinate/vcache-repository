#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
source "$SCRIPT_DIR/lib.sh"
smoke_setup deb "$@"
URL=$REPOSITORY_PUBLIC_URL
config="$URL/apt/$FAMILY/$TARGET"
if [[ $PUBLISH_MODE == archive ]]; then
  config+="/releases/$RELEASE_ID"
fi
smoke_with_retries docker run --rm --platform "$PLATFORM" -v "$STAGE:/stage:ro" "$IMAGE" bash -euxo pipefail -c '
  apt-get update
  apt-get install -y --no-install-recommends ca-certificates curl gnupg
  install -d -m 0755 /etc/apt/keyrings
  curl --fail --silent --show-error "$0/vcache-archive-keyring.asc" -o /etc/apt/keyrings/vcache-archive-keyring.asc
  test "$(gpg --show-keys --with-colons /etc/apt/keyrings/vcache-archive-keyring.asc | awk -F: '\''$1 == "fpr" {print $10; exit}'\'')" = "$1"
  curl --fail --silent --show-error "$2" -o /etc/apt/sources.list.d/vcache.sources
  if grep -Fq "packages.varnish-software.com" /etc/apt/sources.list.d/vcache.sources; then
    curl --fail --silent --show-error https://packages.varnish-software.com/varnish/varnish.pub.asc -o /tmp/varnish.asc
    gpg --batch --dearmor -o /etc/apt/keyrings/varnish.gpg /tmp/varnish.asc
  fi
  apt-get update
  # Distro VMOD versions can sort above upstream versions while requiring a
  # different engine ABI. Test the validated release, not that other candidate.
  packages=()
  for file in /stage/*.deb; do
    packages+=("$(dpkg-deb -f "$file" Package)=$(dpkg-deb -f "$file" Version)")
  done
  if grep -Fq "packages.varnish-software.com" /etc/apt/sources.list.d/vcache.sources; then
    packages+=("varnish=$3-*")
  fi
  apt-get install -y "${packages[@]}"
  for file in /stage/*.deb; do
    package=$(dpkg-deb -f "$file" Package)
    expected_version=$(dpkg-deb -f "$file" Version)
    expected_architecture=$(dpkg-deb -f "$file" Architecture)
    expected=$(printf "%s\t%s" "$expected_version" "$expected_architecture")
    actual=$(dpkg-query -W -f="\${Version}\t\${Architecture}" "$package")
    test "$actual" = "$expected"
  done
' "$URL" "$REPOSITORY_GPG_FINGERPRINT" "$config/vcache-$FAMILY.sources" "${RELEASE_ID%-r*}"
