# Keep older Vinyl and Varnish releases installable

Users should be able to install an engine and add a matching VMOD later, even after we publish another release. Existing repository URLs should keep following the current release. Selecting a fixed release should take one change to the user's repository configuration.

## Implementation plan

1. Publish a separate signed repository for each family, target, engine version and package revision. Use `<format>/<family>/<target>/releases/<version>-r<revision>/` under the public base URL. Each directory contains its own packages, metadata and client configuration. Exact revisions matter because VMODs depend on the exact engine build. Keeping each set together also avoids selecting a VMOD based on how its upstream version sorts.
2. Publish the fixed repository first, then update the existing default repository for a normal release. Provide an archive mode that only writes the fixed repository. Keep signature verification, immutable payload checks, ordered uploads, cache purges and safe retries in both modes. Reject accidental downgrades of the default.
3. Keep the existing producer rules for normal releases. For the legacy 9.1.0, Vinyl 9.0.1 and Varnish 9.0.4 builds, pin the exact producer checksum manifests in Git and allow only those inputs in archive mode. Verify every package against its manifest and native metadata before signing. Never sign arbitrary files discovered in the bucket.
4. Link completed releases from each target, ordered by numeric version and revision. Show the packages, configuration link and installation instructions for the selected build. Distinguish retained files from packages available through a signed repository. Explain how to stay on a release and how to resume updates.
5. Exercise both formats in disposable Debian and AlmaLinux containers with temporary signing keys and a local object store. Publish two builds, retry the older one in archive mode, check the default still selects the newer build and install the older engine with a matching VMOD. Check signatures, immutable collisions, incomplete uploads, page regeneration and purge retries. Validate the legacy manifests against the producer.

## Rollout

After review, seed the current 9.1.1 revision 3 repositories for both families, then publish the earlier builds in archive mode on all six targets. Check one target per format before expanding to the other architectures. Verify that the default still serves 9.1.1, the release selector links to each completed repository, and native clients can install the selected versions. Record availability in the release notes only after publication and public installation checks succeed.

The fixed repositories deliberately duplicate small package sets so each can use native relative package paths. They receive no automatic fixes from later builds. Users who want those fixes must switch releases or return to the default repository.
