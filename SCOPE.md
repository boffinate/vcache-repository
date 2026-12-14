# Scope

This repository distributes signed APT and RPM repositories for completed releases of `vcache-packaging`. Each target offers a current repository and separate immutable release repositories. Vinyl and legacy Varnish releases include engine packages and matching VMODs; adopted Varnish releases contain additional VMODs for the authenticated official engine provider.

In scope: strict release fetching and checksum validation, native package metadata checks, archive signing, family/target repository generation, immutable payload retries, ordered R2 uploads, cache purge of the URLs a publication replaced, a generated static site for browsing the published roots, public client configuration, and clean native-client smoke tests.

The distributor excludes source acquisition, catalogs, compatibility matrices, package recipes, builds, source archives, cumulative indexes spanning engine builds, arbitrary bucket snapshots, updateinfo/comps/modules, custom servers, workers, listings for directory URLs without a trailing slash, provenance attestations, publication ledgers, automated key rollover and deletion or synchronization of R2 objects.

The producer remains authoritative for package identity and build quality. This repository never consumes raw Actions artifacts and never imports producer catalog or build logic.
