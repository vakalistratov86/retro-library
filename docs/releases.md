# Release workflow

A published GitHub release triggers the [CI workflow](../.github/workflows/ci.yml). Pull requests, pushes to main and version tags run the read-only checks. Only the release job has permission to push the image and attach release files. The job uses the temporary GitHub Actions token. It needs no personal registry password.

## Cut a release

1. Set the exact version in `VERSION.txt` and the local image name in `compose.yaml`. Update the changelog and installation examples. Run `python scripts/check_release.py`.
2. Run the tests and merge the reviewed source. Create the tag `vX.Y.Z-rc.N` for a release candidate or `vX.Y.Z` for a stable release.
3. Publish a GitHub **prerelease** for an RC or a regular release for the final version. A mismatched tag, version or release type blocks publication to GHCR. A draft can be prepared in advance.
4. Check the CI summary and the release files. The image is tagged with the exact version without the leading `v`. The workflow leaves `latest` untouched. Each release has its own version. If a publishing job fails, fix the cause and rerun it for the same commit, or cut a new version for code changes.
5. On first publication, verify the package visibility in GitHub package settings and confirm an unauthenticated pull from a clean Docker environment. Public repository and package visibility are separate settings.

The tests cover the Python service and web assets. The release job starts the built image and checks the downloaded image by digest with networking disabled, temporary data directories and a read-only root filesystem.

## Verify the downloads

The release includes source code, a Linux AMD64 Docker archive, a registry digest in `retro-library-image.txt` and `SHA256SUMS.txt`. From the directory containing all four files, run the following for this candidate.

```sh
sha256sum -c SHA256SUMS.txt
docker pull "$(cat retro-library-image.txt)"
```

For offline evaluation, verify the downloads first, then load the container archive with `docker load -i retro-library-1.9.1-rc.1-linux-amd64.tar.gz`. The archive contains only the application image. The [TrueNAS guide](truenas.md) describes isolated testing, storage, updates and rollback.
