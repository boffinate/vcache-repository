#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
source "$SCRIPT_DIR/lib.sh"
smoke_setup rpm "$@"
URL=$REPOSITORY_PUBLIC_URL
config="$URL/rpm/$FAMILY"
if [[ $PUBLISH_MODE == archive ]]; then
  config+="/$TARGET/releases/$RELEASE_ID"
fi
smoke_with_retries docker run --rm --platform "$PLATFORM" -v "$STAGE:/stage:ro" "$IMAGE" bash -euxo pipefail -c '
  dnf --version
  dnf -y install ca-certificates curl-minimal gnupg2
  /usr/bin/curl --fail --silent --show-error "$0/vcache-archive-keyring.asc" -o /etc/pki/rpm-gpg/vcache-archive-keyring.asc
  test "$(gpg --show-keys --with-colons /etc/pki/rpm-gpg/vcache-archive-keyring.asc | awk -F: '\''$1 == "fpr" {print $10; exit}'\'')" = "$1"
  /usr/bin/curl --fail --silent --show-error "$2" -o /etc/yum.repos.d/vcache.repo
  grep -q "gpgcheck=1" /etc/yum.repos.d/vcache.repo
  grep -q "repo_gpgcheck=1" /etc/yum.repos.d/vcache.repo
  dnf -y install epel-release
  dnf -y makecache
  packages=()
  for file in /stage/*.rpm; do
    packages+=("$(rpm -qp --qf "%{NEVRA}" "$file")")
  done
  if grep -Fq "packages.varnish-software.com" /etc/yum.repos.d/vcache.repo; then
    packages+=("varnish-$3")
  fi
  dnf -y install "${packages[@]}"
  for file in /stage/*.rpm; do
    package=$(rpm -qp --qf "%{NAME}" "$file")
    expected_nevra=$(rpm -qp --qf "%{NEVRA}" "$file")
    actual_nevra=$(rpm -q --qf "%{NEVRA}" "$package")
    test "$actual_nevra" = "$expected_nevra"
  done
' "$URL" "$REPOSITORY_GPG_FINGERPRINT" "$config/vcache-$FAMILY.repo" "${RELEASE_ID%-r*}"
