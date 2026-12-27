# Varnish Cache and Vinyl Cache package repository

The repositories provide signed Debian and RPM packages for Vinyl Cache and additional Varnish VMODs and stevedores. Starting with Varnish `9.1.1-r4`, Varnish Software supplies the engine, SDK and its own VMODs through its official repository; our repository supplies additional VMODs such as cachetag. Earlier fixed Varnish releases retain our source-built engine packages. We publish packages for these systems.

- Debian 13 on amd64 and arm64
- Ubuntu 26.04 on amd64 and arm64
- Enterprise Linux 10 on x86_64 and aarch64

Open [Targets](https://packages.boffinate.com/vinyl-cache/#targets) and choose your system, architecture and engine. **Current** follows new releases. To stay on an older build, choose its version and revision under **Releases**. For example, `9.1.0-r4` means engine 9.1.0, package revision 4. Only builds listed there have a fixed repository for that target.

Vinyl VMODs and legacy Varnish VMODs depend on the exact engine build. New Varnish VMODs depend on the official runtime and its strict ABI capability, allowing compatible engine packaging revisions without a VMOD rebuild. Choose the repository that matches your installed engine to add a VMOD without upgrading. Our fixed repositories keep their selected packages and receive no later fixes. A fixed Varnish release using the official engine can still receive compatible engine packaging revisions from the official repository. Switching repositories does not downgrade installed packages or prevent updates from other configured sources.

From `9.1.1-r5`, [Hogan](https://github.com/boffinate/stevedore-hogan) is available as `vinyl-stevedore-hogan` and `varnish-stevedore-hogan`. For Buddy and Fellow, install `vinyl-stevedore-slash`. These packages follow the same engine version rules as cachetag. Installation leaves the running service's storage configuration unchanged.

Read the [package release notes](CHANGELOG.md) for new or retired packages, compatibility changes, and actions to take before upgrading. Changes marked Unreleased are not yet published.

Packages are served from `https://packages.boffinate.com/vinyl-cache`. The setup steps below install the repository's public signing key, check its fingerprint, and configure your package manager to verify both packages and repository metadata.

The archive-key fingerprint is:

~~~
AED8146A22F2973E48AE6A1118361320BD4BACCD
~~~

## Debian 13 and Ubuntu 26.04

Choose `debian-13-amd64`, `debian-13-arm64`, `ubuntu-26.04-amd64` or `ubuntu-26.04-arm64`. Set `family` to `varnish` or `vinyl`. Leave `release` empty for current packages or set it to the release ID shown for your target before running the setup commands.

~~~sh
url=https://packages.boffinate.com/vinyl-cache
family=vinyl
target=debian-13-amd64
release=
fingerprint=AED8146A22F2973E48AE6A1118361320BD4BACCD

sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg
if [ "$family" = varnish ]; then
  curl -fsSL https://packages.varnish-software.com/varnish/varnish.pub.asc -o /tmp/varnish.pub.asc
  sudo install -d -m 0755 /etc/apt/keyrings
  sudo gpg --batch --yes --dearmor -o /etc/apt/keyrings/varnish.gpg /tmp/varnish.pub.asc
fi
sudo install -d -m 0755 /etc/apt/keyrings
curl -fsS "$url/vcache-archive-keyring.asc" -o /tmp/vcache-archive-keyring.asc
test "$(gpg --show-keys --with-colons /tmp/vcache-archive-keyring.asc | awk -F: '$1 == "fpr" {print $10; exit}')" = "$fingerprint"
sudo install -m 0644 /tmp/vcache-archive-keyring.asc /etc/apt/keyrings/vcache-archive-keyring.asc
repo="$url/apt/$family/$target${release:+/releases/$release}"
sudo curl -fsS "$repo/vcache-$family.sources" -o /etc/apt/sources.list.d/vcache.sources && sudo apt-get update
~~~

For current Vinyl Cache, install the engine by name. For a fixed release, use the exact version on its target page.

~~~sh
sudo apt-get install -y vinyl-cache
~~~

With `family=varnish`, install current Varnish Cache the same way.

~~~sh
sudo apt-get install -y varnish
~~~

The development packages are `vinyl-cache-dev` and `varnish-dev`. VMOD packages are named `vinyl-vmod-<name>` or `varnish-vmod-<name>`; browse the current set for your target at `https://packages.boffinate.com/vinyl-cache/` or search it locally:

~~~sh
sudo apt-get install -y vinyl-cache-dev vinyl-vmod-cachetag
apt-cache search '^(vinyl|varnish)-(vmod|stevedore)-'
~~~

If another repository supplies the same package, check `apt-cache policy PACKAGE` and select the version in the release table with `sudo apt-get install PACKAGE=VERSION`. For example, with the Vinyl `9.1.0-r4` repository enabled, you can install the engine and add cachetag later.

~~~sh
sudo apt-get install vinyl-cache=9.1.0-4
sudo apt-get install vinyl-vmod-cachetag=1.0.3-1~vinyl9.1.0.4
~~~

## Enterprise Linux 10

The RPM repository supports x86_64 and aarch64. Set `family` to `varnish` or `vinyl`. Leave `release` empty to follow current packages or set it to the release ID shown for your architecture.

~~~sh
url=https://packages.boffinate.com/vinyl-cache
family=vinyl
release=
fingerprint=AED8146A22F2973E48AE6A1118361320BD4BACCD

sudo dnf install -y ca-certificates curl-minimal gnupg2
curl -fsS "$url/vcache-archive-keyring.asc" -o /tmp/vcache-archive-keyring.asc
test "$(gpg --show-keys --with-colons /tmp/vcache-archive-keyring.asc | awk -F: '$1 == "fpr" {print $10; exit}')" = "$fingerprint"
sudo install -m 0644 /tmp/vcache-archive-keyring.asc /etc/pki/rpm-gpg/vcache-archive-keyring.asc
repo="$url/rpm/$family${release:+/el10-$(uname -m)/releases/$release}"
sudo curl -fsS "$repo/vcache-$family.repo" -o /etc/yum.repos.d/vcache.repo
grep -qx 'gpgcheck=1' /etc/yum.repos.d/vcache.repo
grep -qx 'repo_gpgcheck=1' /etc/yum.repos.d/vcache.repo
sudo dnf install -y epel-release
sudo dnf makecache --refresh
~~~

EPEL is required because the Vinyl Cache RPMs use `jemalloc` and `libunwind` from EPEL. Install `epel-release` in its own transaction before refreshing metadata, as shown above.

For current Vinyl Cache, install the engine by name. For a fixed release, use the exact version on its target page.

~~~sh
sudo dnf install -y vinyl-cache
~~~

With `family=varnish`, install current Varnish Cache the same way.

~~~sh
sudo dnf install -y varnish
~~~

The development packages are `vinyl-cache-devel` and `varnish-devel`. VMOD packages are named `vinyl-vmod-<name>` or `varnish-vmod-<name>`; browse the current set for your target at `https://packages.boffinate.com/vinyl-cache/` or search it locally:

~~~sh
sudo dnf install -y vinyl-cache-devel vinyl-vmod-cachetag
dnf search vmod stevedore
~~~

With the Vinyl `9.1.0-r4` repository enabled, select the version and release from the package table to install that build and its matching cachetag package.

~~~sh
sudo dnf install vinyl-cache-9.1.0-4.el10
sudo dnf install vinyl-vmod-cachetag-1.0.3-1.vinyl9.1.0.4.el10
~~~

## Migrating an existing Varnish installation

Varnish `9.1.1-r4` and later use Varnish Software's engine packages. Configure both repository keys and download the new Varnish repository configuration before migration. The APT configuration includes the official Varnish source; the RPM configuration includes a separate official repository section. Our RPMs retain package and metadata signature checks. The official RPM repository authenticates its metadata (`repo_gpgcheck=1`) and distributes unsigned individual RPMs (`gpgcheck=0` in that section only).

An installed `varnish` revision 3 sorts above official revision 1. A normal upgrade will not perform this migration. Inventory installed `varnish-vmod-*` packages, choose replacements and review the complete native transaction in a maintenance window. APT needs an explicit official engine version and `--allow-downgrades`; DNF needs an explicit engine version and may require `--allowerasing`. Include any installed development package and every retained VMOD in that transaction. Inspect removals before accepting it, review service/configuration differences, and verify VCL imports before restarting.

Official module ownership also changes some package names:

- `varnish-vmod-cfg` → `vmod-cfg`
- `varnish-vmod-digest` → `vmod-digest`
- `varnish-vmod-geoip2` → `vmod-geoip2`
- `varnish-vmod-oidc` → `vmod-oidc`
- `varnish-vmod-redis` → `vmod-redis`
- `varnish-vmod-uuid` → `vmod-uuid`
- `varnish-vmod-varnish-modules` → `varnish-modules`

Our `varnish-vmod-cachetag` and other additional VMODs retain their package names. Their new versions identify the engine source, VMOD source and independent VMOD packaging revision; the `rN` repository release identifies the whole published VMOD set. We tested explicit Debian and RPM migrations from our real revision 3 packages to official revision 1, including cachetag upgrade and cfg replacement. See the producer's [adoption and migration notes](https://github.com/boffinate/vcache-packaging/blob/main/docs/official-varnish-adoption.md).

An installed RPM may have the same version as upstream's package. DNF can reinstall the official engine to satisfy the ABI dependency, but that does not replace old upstream-owned VMOD packages automatically. Explicitly review those replacements even when the engine version number stays unchanged. Debian's old revision 1 also needs a downgrade because `-1` sorts above upstream's `-1~trixie`.

## Updates and removal

To resume updates, repeat setup for the same family and target with `release=` empty. Replace the existing configuration file so that you have only one repository enabled for that family. Check the package release notes before upgrading the engine and its VMODs together.

Use your normal package-manager upgrade command to receive signed updates:

~~~sh
sudo apt-get update && sudo apt-get upgrade
sudo dnf upgrade
~~~

To stop using this repository without removing installed packages, remove its configuration and key, then refresh metadata:

~~~sh
sudo rm /etc/apt/sources.list.d/vcache.sources /etc/apt/keyrings/vcache-archive-keyring.asc
sudo apt-get update

sudo rm /etc/yum.repos.d/vcache.repo /etc/pki/rpm-gpg/vcache-archive-keyring.asc
sudo dnf makecache
~~~

Remove either engine or a VMOD separately with its exact package name if you no longer need it.

## Source, bugs, and feature requests

There are two open-source repositories powering this:

- [vcache-packaging](https://github.com/boffinate/vcache-packaging) builds the packages: it controls which VMODs to include, compiles them against Varnish Cache and Vinyl Cache, and maintains the compatibility matrix showing which VMOD versions work with which engine versions.
- [vcache-repository](https://github.com/boffinate/vcache-repository) signs and publishes the packages, builds the APT and RPM repositories, and the repository browser.

We welcome bug reports and feature requests. If a package's contents are wrong, a build fails, or you want a new VMOD, open an issue on [vcache-packaging](https://github.com/boffinate/vcache-packaging/issues). If you hit trouble installing, verifying, or downloading packages from this site, open an issue on [vcache-repository](https://github.com/boffinate/vcache-repository/issues).

<!-- BEGIN_EXCLUDE -->
## Maintainers

Repository commissioning, publication, and recovery procedures are in [the maintainer guide](docs/20260823_1348_guide_repository-operations.md). Those instructions are for people operating the signing key, GitHub environment, and Cloudflare R2 publication workflow.
<!-- END_EXCLUDE -->
