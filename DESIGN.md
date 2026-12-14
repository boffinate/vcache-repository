# Design

Status: normative for the v1 sibling distributor.

## Input contract

The producer repository is the checked-in constant `boffinate/vcache-packaging` in `tools/release.py`. Dispatch accepts `source_tag` in the form `<engine-id>-r<package_revision>-<target-id>` and a `publish_mode` of `current` (default) or `archive`. Each producer release must be public, final and immutable. The positive decimal revision has no leading zeroes. It matches native revisions for source-built cohorts; for official-provider Varnish it identifies our VMOD publication cohort independently of engine and VMOD package revisions. The maintainer driver requires an explicit engine and revision and verifies that all selected target tags resolve to one packaging commit before dispatching.

The only exception to producer immutability is an exact match in `legacy-manifests.tsv` in archive mode. These releases predate revisioned producer tags. The distributor resolves the canonical identifier to the original tag without the revision. The driver checks the manifest digest reported by GitHub. Fetch verifies the downloaded `SHA256SUMS` against the Git pin before downloading packages. Validation repeats this check on the transferred stage before native package inspection and signing. A changed manifest or package stops the run. This pins the reviewed bytes and cannot establish their provenance before the pin was recorded.

`SHA256SUMS` uses lowercase SHA-256, two spaces, and basename-only filenames. It covers every package and not itself. Validation resolves one release, downloads by asset ID into a temporary directory, verifies the exact asset set and checksums, matches the tag to `routes.tsv`, and checks native package metadata before secrets or R2 are available. Validation requires runtime and development engine packages for source-built cohorts and rejects duplicate native package identities. A VMOD-only Varnish cohort instead requires independently versioned `varnish-vmod-*` packages for the tag's engine source version, native runtime-presence dependencies and one common strict ABI capability. It rejects revision locks and mixed ABI requirements. New Varnish client configurations add the authenticated official provider; historical source-built archives keep their existing contract. The producer catalog gate remains authoritative for the complete promoted VMOD cohort; the distributor does not maintain a second copy of that catalog. It is an integrity contract, not provenance.

## Routes and roots

`routes.tsv` lists the allowed targets. Package files remain authoritative for family, version, revision and package identity. The default root is `vinyl-cache/<format>/<family>/<target>/`. Each fixed root adds `releases/<version>-r<revision>/`. Each root has its own package set and signed indexes so that a client can add a matching VMOD later without enabling other builds. Each fixed root carries a client configuration for that target. The default RPM configuration stays at family level to serve both architectures. `REPOSITORY_PUBLIC_URL` corresponds to the `vinyl-cache/` prefix.

## Signing

The checked-in key is public. Commissioning supplies one dedicated archive private key to a protected, main-only, reviewer-gated environment. The job imports it into a mode-0700 temporary `GNUPGHOME`, requires the configured full fingerprint and signing capability, and removes the directory on exit. Keep an encrypted backup and revocation certificate outside GitHub; replacement is a manual trust-root migration.

## Publication

Both modes publish the fixed root first. Reserve its exact set of inputs with a conditional write of the original producer manifest to `producer-SHA256SUMS`. This records the original asset names and hashes, before Debian filename normalization and RPM signing. Clients use the signed native indexes to verify the distributed files. Upload packages, supporting metadata, signed top-level metadata and finally the client configuration. A retry may regenerate signatures and indexes for the same package set. Never overwrite or delete payloads or use `sync --delete`.

Only current mode updates the default root. Before writing, compare the requested engine version and revision numerically with both `current-release` and the engine packages already in the default pool. The pool covers targets without a marker and interrupted publications. Reject older builds. Write `current-release` after the default repository is complete. Archive mode leaves the default package repository untouched. Site regeneration updates the release links in either mode.

The serialized workflow is the only writer using its dedicated R2 credential. R2 uses a custom domain and a cache rule for the `vinyl-cache/` prefix. Cache payloads and producer manifests for one year, the public key for one hour, and replaceable indexes and client configuration for ten minutes. Purge only the recorded URLs. Keep the metadata for each signed root together in one purge request. A failed purge fails publication. Retry the same release and mode to repeat the purge.

## Site

A generated static site makes the published roots browsable. `scripts/publish-site.sh` lists the bucket and writes one page per directory plus a root page built from `README.md` and `routes.tsv`; the bucket and those two files are the only sources of truth. README regions between `<!-- BEGIN_EXCLUDE -->` and `<!-- END_EXCLUDE -->` lines are left out of the root page, so GitHub-only material such as maintainer pointers never reaches users of the site. `index.html` is reserved: publishers refuse a generated tree that contains one, and listings never show it as an entry. Pages are uploaded single-part so their stored ETag remains an MD5 the next run can compare, which makes an unchanged site a zero-upload, zero-purge run. Directory URLs are served through a Cloudflare URL-rewrite rule that appends `index.html`. There are no workers and no server-side code.

The browser advertises a fixed repository when its configuration, signed metadata, package index and payloads are present. APT tables use the corresponding `Packages` index. The RPM publisher records native name, version, release and architecture alongside each asset basename in `rpm-packages.tsv` because GitHub can replace a tilde in the filename with a dot. The site matches the rows against the files in the fixed root. The current RPM table uses the completed fixed release named by `current-release`. Until a target has that marker and archive, the page labels retained RPMs as stored files.

The publisher runs in the route's native Debian, Ubuntu or AlmaLinux utility container. A fresh client installs the exact staged versions from the fixed root. A current publication also checks the default root in a second fresh container.

APT uses `reprepro` with `SignWith`, and verifies `Release`, `Release.gpg`, and `InRelease`. RPM payloads use `rpmsign`; validation requires `rpmkeys --checksig --verbose` to report an `OK` OpenPGP signature, because digest-only success is not a signature. `createrepo_c` metadata is accompanied by armored `repomd.xml.asc`. Generated clients require `gpgcheck=1`, `repo_gpgcheck=1`, TLS verification, and an explicit APT `Signed-By` path.

## Retry contract

Debian retries compare whole-file SHA-256 with the producer checksum. RPM retries compare NEVRA, `SHA256HEADER`, and `PAYLOADDIGEST`, then verify the existing archive-key signature and reuse exact signed bytes. A mismatch fails and requests a producer package-revision bump.

When seeding an immutable release, the RPM publisher can reuse an exact match from the default pool. A pinned legacy release has a separate history. Some retained 9.0 VMODs have the same filenames and payloads as the producer assets but different build timestamps and header digests. For these releases, sign the pinned producer bytes in the fixed root and check retries against that root alone. Leave retained objects at their original URLs untouched.

Official-provider Varnish publication does not copy official engine binaries into our pool. The APT client configuration includes both repositories with separate Signed-By keys. The RPM client configuration keeps `gpgcheck=1` and `repo_gpgcheck=1` for our VMODs and uses the official repository's metadata signature policy in its own section. Repository smoke tests prepare both keys and select an official runtime matching the published engine source while permitting packaging revisions. Site pages recognize VMOD-only cohorts and explain provider ownership. Current metadata excludes historical engine payloads, while existing immutable payload URLs and fixed source-built archives remain intact. Migration from higher installed revisions requires an administrator's explicit downgrade/replacement transaction; installing new repository configuration alone does not migrate the engine.
