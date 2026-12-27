# TrueNAS SCALE

## Test the release candidate

**1.9.1-rc.1** is a prerelease for `linux/amd64`. On a separate Docker test host, pull the versioned image from GitHub Container Registry (GHCR). This runs the service with temporary data, no network access and no published ports.

```sh
docker pull ghcr.io/vakalistratov86/retro-library:1.9.1-rc.1
docker run --rm --name retro-library-rc-test --network none --read-only \
  --tmpfs /tmp:mode=1777,size=64m \
  --tmpfs /library:uid=1000,gid=1000,mode=0700 \
  --tmpfs /state:uid=1000,gid=1000,mode=0700 \
  -e APPLE_TV_HOST=127.0.0.1 -e METADATA_ENABLED=false -e THEME_CATALOG_ONLINE=false \
  ghcr.io/vakalistratov86/retro-library:1.9.1-rc.1
```

In another terminal, run `docker inspect --format '{{.State.Health.Status}}' retro-library-rc-test`. Allow about a minute for the first check. The container should become healthy while waiting for RetroArch. Press Ctrl+C in the first terminal to discard the test. For upgrade tests use separate writable copies of both data directories and keep networking disabled.

## Install with Docker-based Custom Apps

1. Create persistent datasets for the library and private state. Grant the container UID/GID read and write access to these two paths. The example uses `1000:1000`.
2. In **Apps → Discover Apps → Install via YAML**, paste the example below. Replace `POOL`, the NAS LAN address and the Apple TV address. The UI has no login. Bind it only to a trusted LAN.
3. Use a real Apple TV address only when ready for automatic synchronization. To install offline themes, unpack the [local catalog](https://github.com/vakalistratov86/retroarch-themes/releases/download/v2.3.0/theme-store.zip) under the state directory and set `THEME_CATALOG_ONLINE` to `"false"`.

```yaml
services:
  retro-library:
    image: ghcr.io/vakalistratov86/retro-library:1.9.1-rc.1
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

**Local build.** From the release source tree use `docker build -t retro-library:1.9.1-rc.1 .`. For an image already on the NAS use `image: retro-library:1.9.1-rc.1` and add `pull_policy: never` under the service. Remove that policy when switching to GHCR so TrueNAS can fetch the image.

## Update and rollback

Save the current YAML and retain the prior image. Stop the app and take snapshots of both datasets together. Change the image tag in the existing app, keep the same mounts and UID/GID, then redeploy. Never run two instances against the same datasets.

To roll back, stop the candidate and save any new data before restoring the previous YAML. For the locally built 1.9.0 image use `image: retro-library:1.9.0` with `pull_policy: never`. If you need the exact pre-upgrade data, restore both snapshots together before starting the previous version.

Official references: [TrueNAS custom apps](https://apps.truenas.com/managing-apps/installing-custom-apps/), [RetroArch playlists and thumbnails](https://docs.libretro.com/guides/roms-playlists-thumbnails/).
