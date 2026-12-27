# TrueNAS SCALE

[English](truenas.md) · [Retro Library](README.ru.md) · [Релизы](releases.ru.md) · [Резервные копии](backup-recovery.ru.md)

## Зачем запускать Retro Library на TrueNAS

Retro Library хранит коллекцию на NAS, чтобы после [очистки кэша tvOS](https://developer.apple.com/videos/play/wwdc2023/10256/?time=981) не пришлось загружать игры заново вручную. [Libretro предупреждает о риске для игр, сохранений и состояний RetroArch](https://docs.libretro.com/guides/install-ios/#tvos). Если включена автоматическая проверка, сервис дожидается подключения к файловому серверу RetroArch на Apple TV, сверяет выбранные игры и возвращает недостающие файлы с NAS.

Выделите постоянные наборы данных для **обеих** папок. В `/library` хранится коллекция, в `/state` — выбор игр, настройки и [история сохранений](saves.ru.md). Выйдя из игры, оставьте RetroArch открытым, чтобы сервис успел получить поддерживаемые сохранения. Восстановить можно только прогресс, который уже попал на NAS. Создавайте резервные копии обоих наборов вместе.

Руководство описывает установку пользовательского приложения **Custom App** через Docker Compose. Для этого не нужна публикация в каталоге TrueNAS.

## Проверка тестовой сборки 2.0

**Retro Library 2.0.0-rc.1.** На отдельном компьютере с Docker откройте каталог с исходным кодом 2.0. Соберите локальный образ и проверьте его запуск.

```sh
docker build --platform linux/amd64 -t retro-library:2.0.0-rc.1 .
bash scripts/check_image.sh retro-library:2.0.0-rc.1
```

Скрипт запускает временный контейнер без внешней сети и открытых портов. Он создаёт временные каталоги, проверяет сервис и файлы веб-интерфейса, затем удаляет контейнер. Для проверки обновления подготовьте отдельные копии **обоих** каталогов с правом записи. Сеть оставьте отключённой. Используйте имитацию устройства. Не подключайте рабочие наборы данных NAS и настоящую Apple TV.

## Проверка опубликованного образа

Предварительная сборка **2.0.0-rc.1** предназначена для `linux/amd64`. Команды ниже загружают эту версию из GitHub Container Registry (GHCR) и запускают её с временными данными без доступа к сети.

```sh
docker pull ghcr.io/vakalistratov86/retro-library:2.0.0-rc.1
docker run --rm --name retro-library-rc-test --network none --read-only \
  --tmpfs /tmp:mode=1777,size=64m \
  --tmpfs /library:uid=1000,gid=1000,mode=0700 \
  --tmpfs /state:uid=1000,gid=1000,mode=0700 \
  -e APPLE_TV_HOST=127.0.0.1 -e METADATA_ENABLED=false -e THEME_CATALOG_ONLINE=false \
  ghcr.io/vakalistratov86/retro-library:2.0.0-rc.1
```

Во втором терминале выполните `docker inspect --format '{{.State.Health.Status}}' retro-library-rc-test`. На первую проверку может уйти около минуты. Даже в ожидании RetroArch контейнер должен получить статус `healthy`. Нажмите Ctrl+C в первом терминале, чтобы остановить проверку и удалить временные данные.

## Установка через Custom Apps с Docker

Ниже приведён пример для **кандидата 2.0.0-rc.1**. Эта конфигурация открывает доступ к интерфейсу в локальной сети и разрешает связь с Apple TV. Применяйте её, когда будете готовы к автоматической синхронизации.

1. Создайте два постоянных набора данных для библиотеки и закрытых служебных файлов. Дайте пользователю и группе контейнера право чтения и записи в оба каталога. В примере UID и GID равны `1000:1000`.
2. В **Apps → Discover Apps → Install via YAML** вставьте пример ниже. Замените `POOL`, локальный адрес NAS и адрес Apple TV. В интерфейсе нет авторизации. Открывайте доступ только в доверенной локальной сети.
3. Для [автономного каталога тем](profiles.ru.md#выбор-источника) распакуйте [архив каталога](https://github.com/vakalistratov86/retroarch-themes/releases/download/v2.3.0/theme-store.zip) в каталог служебных файлов и задайте `THEME_CATALOG_ONLINE` значение `"false"`.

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
      - "192.0.2.20:30808:8080" # Замените на локальный адрес NAS
    environment:
      APPLE_TV_HOST: "192.0.2.10" # Замените на адрес Apple TV
      RETROARCH_BUILD: "unknown" # Укажите app-store-1.22.2 только для этой сборки tvOS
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

После запуска откройте `http://<NAS-LAN-IP>:30808`. Если адрес Apple TV часто меняется, закрепите его в настройках роутера.

**Локальная сборка кандидата.** В каталоге исходного кода 2.0.0-rc.1 выполните `docker build -t retro-library:2.0.0-rc.1 .`. Если образ уже есть на NAS, укажите `image: retro-library:2.0.0-rc.1` и добавьте `pull_policy: never` в параметры сервиса. При переходе на GHCR удалите этот параметр, чтобы TrueNAS мог загружать образ.

## Обновление и откат

Сохраните действующую конфигурацию YAML и предыдущий образ. Остановите приложение и одновременно создайте снимки обоих наборов данных. В существующем приложении измените тег образа, сохраните точки монтирования и UID/GID, затем перезапустите развёртывание. Не запускайте два экземпляра с одними и теми же данными.

Для отката остановите тестовую версию, сохраните новые данные и верните прежний YAML. Для локального образа 1.9.0 используйте `image: retro-library:1.9.0` с параметром `pull_policy: never`. Если требуется вернуть данные к состоянию перед обновлением, восстановите оба снимка вместе до запуска предыдущей версии.

См. [пользовательские приложения TrueNAS](https://apps.truenas.com/managing-apps/installing-custom-apps/) и [плейлисты и миниатюры RetroArch](https://docs.libretro.com/guides/roms-playlists-thumbnails/).
