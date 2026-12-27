# TrueNAS SCALE

[Русский](truenas.ru.md) · [Retro Library](../README.md) · [Releases](releases.md) · [Backups](backup-recovery.md)

## Why run Retro Library on TrueNAS?

Retro Library keeps your collection on the NAS so a [tvOS cache purge](https://developer.apple.com/videos/play/wwdc2023/10256/?time=981) does not mean uploading every game again. [Libretro documents the risk to games, saves and save states](https://docs.libretro.com/guides/install-ios/#tvos). With automatic checks enabled, Retro Library waits for the RetroArch file server on Apple TV, then checks your selection and restores missing files from the NAS.

Use persistent datasets for **both** mounts. `/library` holds the collection and `/state` keeps your selection, settings and [save history](saves.md). Leave RetroArch open after exiting a game so the service can copy supported saves to the NAS. Only previously synced progress can be recovered. Back up both datasets together.

This guide covers a **Custom App** installed with Docker Compose. It does not require a TrueNAS catalog entry.

## Build the release candidate from source

**Retro Library 2.0.0-rc.1.** Use a separate Docker test host. Run these commands from the 2.0 source directory to build a local image and test its startup.

```sh
docker build --platform linux/amd64 -t retro-library:2.0.0-rc.1 .
bash scripts/check_image.sh retro-library:2.0.0-rc.1
```

The check starts a temporary container without external networking or published ports. It uses disposable data directories, checks the service and its web assets, then removes the container. For upgrade tests use separate writable copies of **both** data directories, keep networking disabled and use a simulated device. Keep the live NAS datasets and Apple TV out of the test.

## Test the published container

The **2.0.0-rc.1** prerelease targets `linux/amd64`. The next example pulls that version from GitHub Container Registry (GHCR) and runs it with temporary data and networking disabled.

```sh
docker pull ghcr.io/vakalistratov86/retro-library:2.0.0-rc.1
docker run --rm --name retro-library-rc-test --network none --read-only \
  --tmpfs /tmp:mode=1777,size=64m \
  --tmpfs /library:uid=1000,gid=1000,mode=0700 \
  --tmpfs /state:uid=1000,gid=1000,mode=0700 \
  -e APPLE_TV_HOST=127.0.0.1 -e METADATA_ENABLED=false -e THEME_CATALOG_ONLINE=false \
  ghcr.io/vakalistratov86/retro-library:2.0.0-rc.1
```

In another terminal, run `docker inspect --format '{{.State.Health.Status}}' retro-library-rc-test`. Allow about a minute for the first check. The container should become healthy while waiting for RetroArch. Press Ctrl+C in the first terminal to discard the test.

## Install with Docker-based Custom Apps

The following example is for the **2.0.0-rc.1 candidate**. This configuration publishes the UI on your LAN and enables communication with Apple TV. Use it only when ready for automatic synchronization.

1. Create persistent datasets for the library and private state. Give the container UID/GID read and write access to those paths. The example uses `1000:1000`.
2. In **Apps → Discover Apps → Install via YAML**, paste the example below. Replace `POOL`, the NAS LAN address and the Apple TV address. The UI has no login. Bind it only to a trusted LAN.
3. For an [offline theme catalog](profiles.md#choosing-a-source), unpack the [catalog ZIP](https://github.com/vakalistratov86/retroarch-themes/releases/download/v2.3.0/theme-store.zip) under the state directory and set `THEME_CATALOG_ONLINE` to `"false"`.

```yaml
services:
  retro-library:
    image: ghcr.io/vakalistratov86/retro-library:2.0.0-rc.1
    user: "1000:1000"
    restart: unless-stopped
    read_only: true
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
    ports:
      - "192.0.2.20:30808:8080" # Replace with the NAS LAN address
    environment:
      APPLE_TV_HOST: "192.0.2.10" # Replace with the Apple TV address
      RETROARCH_BUILD: "unknown" # Set app-store-1.22.2 for this specific tvOS build
      SYNC_INTERVAL: "60"
      METADATA_ENABLED: "true"
      THEME_CATALOG_ONLINE: "true"
    volumes:
      - /mnt/POOL/retro-library/library:/library:rw
      - /mnt/POOL/retro-library/state:/state:rw
    tmpfs:
      - /tmp:size=67108864,mode=1777
    mem_limit: 512m
    cpus: 1.0
    logging:
      driver: json-file
      options: {max-size: 10m, max-file: "3"}
```

Open `http://<NAS-LAN-IP>:30808` after deployment. Reserve an address for Apple TV in your router if its address changes frequently.

**Local candidate build.** From the 2.0.0-rc.1 source tree use `docker build -t retro-library:2.0.0-rc.1 .`. For an image already on the NAS use `image: retro-library:2.0.0-rc.1` and add `pull_policy: never` under the service. Remove that policy when switching to GHCR so TrueNAS can fetch the image.

## Update and rollback

Save the current YAML and retain the prior image. Stop the app and take snapshots of both datasets together. Change the image tag in the existing app, keep the same mounts and UID/GID, then redeploy. Never run two instances against the same datasets.

To roll back, stop the candidate and save any new data before restoring the previous YAML. For the locally built 1.9.0 image use `image: retro-library:1.9.0` with `pull_policy: never`. If you need the exact pre-upgrade data, restore both snapshots together before starting the previous version.

See [TrueNAS custom apps](https://apps.truenas.com/managing-apps/installing-custom-apps/) and [RetroArch playlists and thumbnails](https://docs.libretro.com/guides/roms-playlists-thumbnails/).
