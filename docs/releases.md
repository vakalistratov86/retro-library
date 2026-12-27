# Release workflow

[Русский](releases.ru.md) · [Retro Library](../README.md) · [TrueNAS](truenas.md)

**Version 2.0.0 is a development build.** The commands for an existing download below use the previous candidate 1.9.1-rc.1. To test 2.0 locally, follow the [isolated build instructions](truenas.md#test-the-20-development-build).

## Cut a release

Publishing a GitHub release triggers the [CI workflow](../.github/workflows/ci.yml). Pull requests, pushes to main and version tags run the read-only checks. Only the release job can push the image and attach release files. It uses a temporary GitHub Actions token and needs no personal registry password.

1. Set the exact version in `VERSION.txt` and the local image name in `compose.yaml`. Update the changelog and installation examples. Run `python scripts/check_release.py`.
2. Run the tests and merge the reviewed source. Create the tag `vX.Y.Z-rc.N` for a release candidate or `vX.Y.Z` for a stable release.
3. Publish a GitHub **prerelease** for an RC or a regular release for the final version. A mismatched tag, version or release type blocks publication to GHCR. A draft can be prepared in advance.
4. Check the CI summary and release files. The image tag is the exact version without the leading `v`. The workflow leaves `latest` untouched. If a publishing job fails, fix the cause and rerun it for the same commit, or cut a new version for code changes.
5. On first publication, verify package visibility in GitHub package settings and confirm an unauthenticated pull from a clean Docker environment. Repository and package visibility are separate settings.

The tests cover the Python service and web assets. The release job starts the built image and checks the downloaded image by digest with networking disabled, temporary data directories and a read-only root filesystem.

## Verify the downloads

The workflow attaches four files after a successful publication. They contain the source, a Linux AMD64 Docker image, the registry digest in `retro-library-image.txt` and checksums in `SHA256SUMS.txt`. Run the first command in the directory containing all four files. Only after verification succeeds, use the second command to fetch the exact image from GHCR.

```sh
sha256sum -c SHA256SUMS.txt
docker pull "$(cat retro-library-image.txt)"
```

For offline evaluation, run only the checksum command, then load the container archive. For the previous candidate, use `docker load -i retro-library-1.9.1-rc.1-linux-amd64.tar.gz`. The archive contains only the application image. The [TrueNAS guide](truenas.md) describes isolated testing, storage, updates and rollback.
