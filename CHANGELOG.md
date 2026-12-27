# Package release notes

Changes to package availability, compatibility, and installation in the Varnish Cache and Vinyl Cache package repositories. Check the [repository browser](https://packages.boffinate.com/vinyl-cache/) for the packages and versions currently published for your target.

Dated entries describe published changes. Unreleased entries describe planned changes; a merged packaging change does not mean the packages are available yet.

## Unreleased

- **Retired: gossip.** We no longer build or track the gossip VMOD because upstream archived the project and we are not maintaining a fork. The source and existing upstream tags remain available. Gossip was already excluded from package builds, so this decision does not change the package set. It does not uninstall an existing package. [Packaging PR 5](https://github.com/boffinate/vcache-packaging/pull/5), merged 2026-10-12.
- **Updated: redis and cfg for the 9.0 engines.** Upcoming packages for Vinyl Cache 9.0.1 and Varnish Cache 9.0.4 will use redis 23.4 (upstream tag `9.0-23.4`) and cfg 21.3 (tag `9.0-21.3`). The 9.1 engine selections are unchanged. Redis replaces `redis.subnets()` with regexp-based `redis.weights()` and uses `CLUSTER SHARDS` for cluster discovery; review VCL using `redis.subnets()` and your Redis server compatibility before upgrading. Cfg isolates task state between script instances. The affected package names are `vinyl-vmod-redis`, `varnish-vmod-redis`, `vinyl-vmod-cfg`, and `varnish-vmod-cfg`. [Packaging PR 6](https://github.com/boffinate/vcache-packaging/pull/6), merged 2026-10-12. These packages have not been published by that PR.

## 2026-12-27

**Stevedores for 9.1.1 revision 5.** Hogan 0.6.0 ships as `varnish-stevedore-hogan` for Varnish Software's official engine and `vinyl-stevedore-hogan` for Vinyl. Buddy and Fellow ship as `vinyl-stevedore-slash`. If you installed `vinyl-vmod-hogan` or `vinyl-vmod-slash` from an older release, remove it before installing the corresponding new package. The VCL imports and library names stay the same. [Hogan setup](https://github.com/boffinate/stevedore-hogan#quick-start) and [signed packages](https://packages.boffinate.com/vinyl-cache/#targets).

**Hogan 0.6.0 for Vinyl Cache 9.1.1 revision 4.** The original `vinyl-vmod-hogan` package combines persistent storage and cache tag invalidation. It remains available in the [fixed revision 4 Vinyl repositories](https://packages.boffinate.com/vinyl-cache/#targets) for Debian 13 and Ubuntu 26.04 on amd64 and arm64, and Enterprise Linux 10 on x86_64 and aarch64.

Upgrade `vinyl-cache` and any installed Vinyl VMODs together. Installing Hogan leaves your storage settings unchanged. To enable it, [configure the storage extension and VCL hooks](https://github.com/boffinate/vcache-packaging#using-hogan-with-vinyl-cache). If you used a development build, switching between storage formats 5 and 6 starts with a cold cache in either direction. [Packaging commit](https://github.com/boffinate/vcache-packaging/commit/37a7e94221a2182b45c0f3c1cf5cadfa66e6036e).

## 2026-12-14

**Official Varnish engine provider for `9.1.1-r4`.** Signed current and fixed repositories are now available for Debian 13 and Ubuntu 26.04 on amd64 and arm64, and EL10 on x86_64 and aarch64. Varnish Software supplies the runtime, SDK and its own VMODs; our new Varnish releases supply additional VMODs only. All six targets passed native build, runtime and public APT/DNF installation checks. See the [validation results](https://github.com/boffinate/vcache-packaging/blob/main/docs/official-varnish-adoption.md#evidence).

Our VMODs now depend on the runtime and its strict ABI capability, with independent VMOD packaging revisions. Compatible engine packaging revisions can upgrade without rebuilding the VMODs. A fixed VMOD release retains our package set while allowing compatible official engine revisions.

Existing installations need an explicit migration because our engine revision can sort above upstream's, or have the same RPM version with different contents. Configure both repositories and keys, include all retained VMODs and any SDK in the reviewed transaction, and replace overlapping packages such as `varnish-vmod-cfg` with official `vmod-cfg`. Follow the [migration instructions](README.md#migrating-an-existing-varnish-installation). Vinyl packaging and historical fixed releases retain their existing contracts.

## 2026-12-13

**Fixed releases for APT and DNF.** You can now install an older engine or add a matching VMOD without upgrading the engine. Signed repositories are available for Debian 13 and Ubuntu 26.04 on amd64 and arm64, and for Enterprise Linux 10 on x86_64 and aarch64.

| Engine | Fixed releases |
| --- | --- |
| Vinyl Cache | `9.1.1-r3`, `9.1.0-r4`, `9.0.1-r7` |
| Varnish Cache | `9.1.1-r3`, `9.1.0-r3`, `9.0.4-r3` |

Open [Targets](https://packages.boffinate.com/vinyl-cache/#targets), choose your system and engine, then select the exact version and package revision under **Releases**. Replace your existing repository configuration with the file on that page. For example, if you run Vinyl Cache 9.1.0 revision 4, choose `9.1.0-r4` to add a VMOD.

Fixed releases receive no later fixes. **Current** still serves 9.1.1 revision 3 for both engines and follows future updates. Switching repositories alone does not downgrade installed packages or block updates from other sources.

## 2026-12-12

- **Updated: Varnish Cache 9.1.1 revision 3.** Published packages provide `varnish`, `varnish-dev`/`varnish-devel`, and `varnish-vmod-cachetag` 1.0.4. Targets are Debian 13 (amd64 and arm64), Ubuntu 26.04 (amd64 and arm64), and EL10 (x86_64 and aarch64). Upgrade the engine together with its matching VMOD packages. Cachetag 1.0.4 builds natively against the 9.1 SDK and keeps the same VCL API. Source pins also refresh all-healthy, blobsynth, cluster, crypto, dns, file, gcrypt, hoailona, iconv, j, objvar, pipe, re2, and selector for native 9.1 support. Dual-provider VMODs now build against each SDK without source-family translation. The varnish-modules bundle uses version 0.29.0+git20260927. Varnish remains on the 9.1 series; 9.0.5 is not added. [Packaging commit](https://github.com/boffinate/vcache-packaging/commit/9220d23358960aeb4848ae2ac50fec918e25ae44).

- **Updated: Vinyl Cache 9.1.1 revision 3.** Published packages provide `vinyl-cache`, `vinyl-cache-dev`/`vinyl-cache-devel`, and `vinyl-vmod-cachetag` 1.0.4. Targets are Debian 13 (amd64 and arm64), Ubuntu 26.04 (amd64 and arm64), and EL10 (x86_64 and aarch64). Upgrade the engine together with its matching VMOD packages. Cachetag 1.0.4 builds natively against the 9.1 SDK and keeps the same VCL API. Vinyl VMOD updates include cfg 22.1 (fixing ARM64 Lua panics), digest 1.1.1, varnish-modules 0.29.0. Source pins also refresh all-healthy, blobsynth, cluster, crypto, dns, file, gcrypt, hoailona, iconv, j, objvar, pipe, re2, and selector for native 9.1 support. Dual-provider VMODs now build against each SDK without source-family translation. [Packaging commit](https://github.com/boffinate/vcache-packaging/commit/9220d23358960aeb4848ae2ac50fec918e25ae44).
