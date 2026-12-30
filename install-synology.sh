#!/bin/sh
# Synology DSM: install SIP AI without building locally.
set -eu

IMAGE="ghcr.io/frankdoersam/sip_ai:latest"
APP_DIR="${APP_DIR:-/volume1/docker/Agent-SIP}"
RAW="https://raw.githubusercontent.com/FrankDoersam/sip_ai/main"

if ! command -v docker >/dev/null 2>&1; then
  echo "Fehler: Synology Container Manager (Docker) muss installiert sein." >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "Fehler: Docker nicht erreichbar. Per Admin-SSH ausführen bzw. sudo -i." >&2
  exit 1
fi
mkdir -p "$APP_DIR/config" "$APP_DIR/logs"
cd "$APP_DIR"

download() {
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$1" -o "$2"
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "$2" "$1"
  else
    echo "Fehler: curl oder wget benötigt." >&2
    exit 1
  fi
}

download "$RAW/compose.yaml" compose.yaml
if [ ! -f config/config.json ]; then
  download "$RAW/config/config.example.json" config/config.json
  chmod 600 config/config.json
  echo ""
  echo "Erstinstallation: Konfigurationsdatei erstellt:"
  echo "  $APP_DIR/config/config.json"
  echo "Trage SIP-Benutzer, Passwort und Gemini API-Key ein."
  echo "Danach dieses Skript erneut ausführen, um den Container zu starten."
  exit 0
fi
if [ ! -f config/system_prompt.txt ]; then
  download "$RAW/config/system_prompt.txt" config/system_prompt.txt
fi
if grep -Eq 'SIP_BENUTZERNAME|SIP_PASSWORT|GOOGLE_API_KEY' config/config.json; then
  echo "Bitte zuerst die Platzhalter in $APP_DIR/config/config.json ersetzen." >&2
  exit 1
fi

echo "Lade fertiges Image: $IMAGE"
docker compose pull
docker compose up -d --no-build --remove-orphans
echo "Fertig. Logs: docker logs -f sip-ai"
