# Repository operations guide

This guide is for maintainers of the Vinyl Cache package repository. End users should follow the installation instructions in the [README](../README.md).

## Commissioning

1. Review [`keys/vcache-archive-keyring.asc`](../keys/vcache-archive-keyring.asc) against the primary fingerprint below. Record the same value in the protected `production` GitHub environment as `REPOSITORY_GPG_FINGERPRINT`.
2. Store an unencrypted CI export of the matching private archive key, base64 encoded, as `REPOSITORY_GPG_PRIVATE_KEY_B64`. Keep the offline backup encrypted and retain its revocation certificate outside GitHub. Replacing the archive key is a manual trust-root migration, not routine maintenance.
3. Configure `R2_ACCOUNT_ID`, `R2_BUCKET`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, and `REPOSITORY_PUBLIC_URL` in the protected environment. `REPOSITORY_PUBLIC_URL` is the production custom-domain URL mapped to the bucket's `vinyl-cache/` prefix. It must end in `/vinyl-cache`; for this deployment it is `https://packages.boffinate.com/vinyl-cache`. Use a dedicated R2 credential for this workflow without delete permission.
4. Configure four rules on the production custom domain in the Cloudflare dashboard. Do not advertise an `r2.dev` URL.
5. Add `CLOUDFLARE_ZONE_ID` and `CLOUDFLARE_API_TOKEN` to the protected environment. Scope the token to the production zone with the single permission Zone › Cache Purge. Publication purges only the URLs it replaced and never purges the zone.
6. Restrict the `production` environment to `main` and require a reviewer. Add the public URL and fingerprint as repository variables with the same names so the secret-free smoke job can read them.

The four rules are, in dashboard terms:

(a) Cache Rule. Expression:

~~~
(http.host eq "packages.boffinate.com" and starts_with(http.request.uri.path, "/vinyl-cache/"))
~~~

Set cache eligibility to Eligible for cache, Edge TTL to "Use cache-control header if present, use default Cloudflare caching behavior if not", and Browser TTL to Respect origin. Objects published before this rule existed carry no `Cache-Control` and fall back to Cloudflare's status-code defaults, which this mode cannot change: 120 minutes for 200, 206 and 301, and 3 minutes for 404 and 410. Legacy replaceable metadata is therefore cacheable for up to 120 minutes until its target is republished, and republishing purges those URLs, so no client is served a new index against stale files.

(b) URL Rewrite Rule with a dynamic path rewrite. Expression:

~~~
(http.host eq "packages.boffinate.com" and starts_with(http.request.uri.path, "/vinyl-cache/") and ends_with(http.request.uri.path, "/"))
~~~

Rewrite the path to:

~~~
concat(http.request.uri.path, "index.html")
~~~

(c) Redirect Rule. Expression:

~~~
(http.host eq "packages.boffinate.com" and http.request.uri.path eq "/vinyl-cache")
~~~

Static redirect to `https://packages.boffinate.com/vinyl-cache/` with status 301.

(d) Redirect Rule. Expression:

~~~
(http.host eq "packages.boffinate.com" and http.request.uri.path eq "/")
~~~

Static redirect to `https://packages.boffinate.com/vinyl-cache/` with status 301. This one is a convenience: `/` does not match rule (b), so without it the bare host returns R2's 404.

## Cut over to the cached site

Run these steps in order. Steps 1, 2 and 4 are manual.

1. Merge the code and confirm in the Cloudflare dashboard that the R2 credential has list permission. An R2 "Object Read & Write" token includes it.
2. Add `CLOUDFLARE_ZONE_ID` and `CLOUDFLARE_API_TOKEN` to the `production` environment.
3. Republish one live target, or dispatch `site.yml`, while the old cache-bypass rule is still in place. This proves purge and site generation with nothing yet cached.
4. Replace the bypass rule with rules (a) to (d) above.
5. Verify: a newly published payload answers `cache-control: public, max-age=31536000, immutable` and `cf-cache-status: HIT` on a second fetch; a legacy payload has no `cache-control` but still hits within Cloudflare's 120-minute default; `dists/stable/InRelease` answers `max-age=600`; `/vinyl-cache/` returns HTML; `/vinyl-cache` and `/` return 301; a target directory lists `dists/` and `pool/` with no `index.html` entry and shows the package table. Then publish the deferred targets.

## Regenerate the site

Dispatch `site.yml` from `main` to rebuild every page from the current bucket contents without republishing packages; `scripts/dispatch-publish.sh --site` dispatches, approves, and watches it for you. It shares the publication concurrency group, so it can never snapshot a half-uploaded target. Use it after editing `README.md`, which is the source of the root page, or the page template. A run that finds nothing changed uploads nothing and purges nothing.

Expected archive-key fingerprint:

~~~
AED8146A22F2973E48AE6A1118361320BD4BACCD
~~~

The publisher writes the public-key object only when it is absent. If it already exists, its bytes must match the checked-in certificate and this fingerprint.

## Publish a release

Review [the package release notes](../CHANGELOG.md) before publication. Keep pending changes under Unreleased. After publication and public-client smoke checks succeed, move the relevant entries under a `YYYY-MM-DD` heading using the publication date, and name the engine version, package revision, and targets that received the change. If targets publish separately, record the actual coverage and leave the rest pending. A producer PR's merge date is not a publication date.

Write notes for package users: what became available or unavailable, what compatibility changed, and what they need to do. For a retirement, distinguish stopping future builds from removing a package from current repository metadata; neither uninstalls an existing package. For an incompatible VMOD update, name the affected VCL API and point readers to migration guidance where available. Link the relevant producer PR for details. Do not list routine CI changes or imply that a successful compatibility check makes a package available.

The README links these notes from both GitHub and the generated repository site. If only the notes change, the link continues to point to the maintained file on GitHub; no site deployment is needed. Keep one copy in this repository rather than duplicating entries in the producer.

The quick path is the maintainer driver, which needs an authenticated `gh` CLI on a maintainer host:

~~~sh
scripts/dispatch-publish.sh --release vinyl-9.1.1 --revision 3
scripts/dispatch-publish.sh --release vinyl-9.1.1 --revision 3 el10-x86_64
scripts/dispatch-publish.sh --release vinyl-9.1.1 --revision 3 --dry-run
~~~

The first form selects every target in `routes.tsv`. The second restricts publication to the named targets. Use `--dry-run` to check the release and print planned dispatches without starting a workflow. The driver derives each `source_tag` from the engine, revision and target. It checks that all selected producer tags resolve to the same packaging commit. A missing target or mixed commits stop the wave.

After confirmation the driver dispatches one target at a time because the workflow concurrency group retains only one pending run. The driver approves each production gate as the maintainer running it and stops at the first failure. Pass `--no-approve` to approve through the browser. To dispatch by hand, run `publish.yml` from `main` with the same `source_tag` and `publish_mode` shown by the dry run. Wait for `fetch`, `publish` and `smoke` to succeed before starting another target.

The default mode, `current`, publishes a fixed repository for the selected build and updates the existing default URL. It rejects versions or revisions older than those in the default repository. Use `--archive-only` (workflow mode `archive`) to add or repair a fixed repository without touching the default packages, configuration or metadata. Both modes update the website. The workflow verifies the fixed repository in a clean client. Current mode also verifies the default repository in a separate client.

For APT, the workflow uses `reprepro` to sign `Release`, `Release.gpg`, and `InRelease`. For RPM, it signs package payloads with `rpmsign` and repository metadata with a detached OpenPGP signature. Published RPM configuration requires both `gpgcheck=1` and `repo_gpgcheck=1`.

## Seed the release archives

Start by publishing the current build of each engine again. Confirm that the live version and revision still match the commands below. This creates the fixed repository for the current build and records `current-release`. Test one APT and one RPM target first by appending their target IDs, then select the remaining targets. Run each command with `--dry-run` before publication.

~~~sh
scripts/dispatch-publish.sh --release vinyl-9.1.1 --revision 3
scripts/dispatch-publish.sh --release varnish-9.1.1 --revision 3
~~~

For older builds, publish only their fixed repositories. The four legacy releases below predate immutable producer tags. The driver checks the published manifest digest against `legacy-manifests.tsv`. Fetch and signing both verify the actual manifest bytes against that pin. Review the pins before the first publication. If a digest changes, stop and investigate. Leave the existing pin intact.

~~~sh
scripts/dispatch-publish.sh --archive-only --release vinyl-9.1.0 --revision 4
scripts/dispatch-publish.sh --archive-only --release varnish-9.1.0 --revision 3
scripts/dispatch-publish.sh --archive-only --release vinyl-9.0.1 --revision 7
scripts/dispatch-publish.sh --archive-only --release varnish-9.0.4 --revision 3
~~~

The revision must match the engine on the client. For example, Vinyl 9.0.1 revision 7 VMODs cannot satisfy an installation of revision 6. Earlier payloads may still appear in storage. Do not rebuild signed indexes from a directory listing. Only publish a complete set that the producer and distributor can verify. Pinned RPM backfills sign the verified producer files in their own fixed root because some earlier VMODs in the default pool have different build headers under the same filenames.

After each run, check the target's Releases links, the fixed configuration URL, and the installed versions in the smoke logs. Confirm the default is unchanged after an archive run. A site rebuild alone cannot make an old release installable.

## Recover from a failed publication

Retry the same `source_tag` with the same `publish_mode`. A failed job may have reserved the package set or uploaded some immutable payloads. A retry checks the full input set against `producer-SHA256SUMS` and reuses only identical Debian payloads or RPMs with the same NEVRA, header digest, payload digest and archive key signature. It rebuilds and republishes the mutable repository metadata.

Do not delete or manually replace objects to recover from a failed publication. If a retry reports an immutable package collision, leave the repository object in place. Correct the producer input, publish a new positive package revision, and dispatch using the new producer release tag.

If the checked-in public key, configured fingerprint, or private signing key disagree, stop publication and investigate the trust-root configuration. A key replacement needs a documented trust-root migration and a client communication plan; it is not a routine retry. The keyring object is immutable and is never rewritten, so purge `https://packages.boffinate.com/vinyl-cache/vcache-archive-keyring.asc` by hand as part of that migration.

A failed cache purge fails the publication after its objects are uploaded, and it also fails the site step and skips smoke. That is not a repository-integrity incident. Dispatch the same `source_tag` again: a rerun re-records every URL it touches, immutable payloads included, and purges them. Until it succeeds, staleness is bounded by the object's own `Cache-Control`, which is ten minutes for replaceable metadata, or by Cloudflare's 120-minute default for any object published before the cache rule was added.

## Respond to smoke-test failures

The public-client smoke test starts a new native container for every attempt. It retries up to six times with a ten-second delay to allow bounded custom-domain or cache propagation after ordered metadata publication. `SMOKE_ATTEMPTS` accepts 1–10 and `SMOKE_RETRY_DELAY_SECONDS` accepts 0–60; change them only for a documented incident that needs a different bounded window.

A final smoke-test failure is actionable. Retain the workflow logs, check the custom-domain mapping and the `vinyl-cache/` cache rule, fix the external condition, then rerun the same source tag.

Successful smoke output proves that the installed Debian package version and architecture, or installed RPM NEVRA, exactly match the validated producer assets. Treat any mismatch as a repository-integrity incident: stop further dispatches, preserve logs and object identifiers, investigate, and only then retry.

The APT smoke test requests each validated producer version explicitly. A distribution's VMOD version can sort above the upstream version in this repository while requiring an older engine ABI, as Debian 13's `varnish-vmod-digest` does. This check proves the published set installs together; it does not prove APT will choose every package from this repository when asked for unversioned names. Use `apt-cache policy PACKAGE` to inspect candidates and `apt-get install PACKAGE=VERSION` to select a published version when needed.
