FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
LABEL org.opencontainers.image.title="Retro Library" \
      org.opencontainers.image.description="Self-hosted RetroArch game library and recovery for Apple TV" \
      org.opencontainers.image.source="https://github.com/vakalistratov86/retro-library" \
      org.opencontainers.image.licenses="MIT"
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY VERSION.txt game_files.py integrity.py playlist_conflicts.py backup_merge.py verification.js ./
COPY service.py recovery.py profiles.py themes.py card_engine.py theme_catalog.py theme_defaults.json gallery.css gallery.js metadata.py metadata_corrections.json restore_backup.py app.js library.js profiles.js index.html style.css platforms.css profiles.css ./
COPY save_archive.py save_sync.py library_v2.py icons.js LICENSE-lucide.txt game2.js game2.css library2.css manage2.js manage2.css Hybrid.svg ./
COPY i18n.js ./
COPY locales/ ./locales/
COPY fonts/ ./fonts/
COPY web-art/ ./web-art/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 1000:1000
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=5).read()"
CMD ["python", "-B", "-u", "/app/service.py"]
