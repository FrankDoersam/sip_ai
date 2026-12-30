# sip_ai – FRITZ!Box 7590 AX + Pipecat + Gemini Live

Minimaler SIP-Telefonassistent mit nativem Pipecat/Baresip und Google Gemini Live.
Kein Asterisk, LiveKit, Dashboard und keine eigene SIP/RTP-Implementierung.

**Entwicklungsstand:** Docker-Image wird per GitHub Actions gebaut. Echtes SIP REGISTER, Codec-Aushandlung (insbesondere G.722), ankommende Anrufe und Gemini-Sprachqualität sind auf deiner FRITZ!Box noch nicht praktisch nachgewiesen.

## Installation auf Synology per SSH – ohne lokalen Docker-Build

Voraussetzungen: Synology mit **Container Manager**, SSH-Zugang, 64-Bit-CPU (x86-64 oder ARM64), Zugriff auf die FRITZ!Box im selben LAN. Für die Portkonfiguration nutzt der Container Host-Networking.

**Einmalig auf der Synology über SSH als Admin:**

```sh
sudo -i
curl -fsSL https://raw.githubusercontent.com/FrankDoersam/sip_ai/main/install-synology.sh | sh
```

Der erste Aufruf erstellt `/volume1/docker/Agent-SIP/config/config.json` und beendet sich vor dem Start, damit du **nur auf deiner Synology** folgende Werte einträgst: SIP-Registrar-IP, SIP-Benutzername, SIP-Passwort, Gemini-API-Key. Mit File Station oder SSH-Editor bearbeiten. Standard-IP der FRITZ!Box ist häufig `192.168.178.1`.

**Danach erneut denselben Befehl ausführen:** Das veröffentlichte Image wird von `ghcr.io/frankdoersam/sip_ai:latest` gezogen und gestartet. Kein Git-Clone, kein Build auf der NAS.

**Updates:** Den Befehl jederzeit wiederholen. Die lokale JSON und deine Logs bleiben erhalten.

Für Synology mit curl ohne Zertifikatsprüfung bitte **nicht** `-k` verwenden. Alternativ Skript erst lokal herunterladen, prüfen und dann mit `sh install-synology.sh` starten:

```sh
curl -fSL https://raw.githubusercontent.com/FrankDoersam/sip_ai/main/install-synology.sh -o install-synology.sh
less install-synology.sh
sudo sh install-synology.sh
```

**Wichtig: GHCR-Paket-Sichtbarkeit**: Bei öffentlichem Repository ist das Docker-Paket nicht automatisch öffentlich. Unter GitHub → Packages → `sip_ai` → Package Settings → Change visibility auf **Public** stellen. Falls du es privat lassen möchtest, auf der Synology `docker login ghcr.io` mit einem Token mit `read:packages` nutzen.

## Konfiguration und Logs

- `/volume1/docker/Agent-SIP/config/config.json` – lokal, Klartext, mit `chmod 600` schützen.
- `/volume1/docker/Agent-SIP/config/system_prompt.txt` – deutsche Aussprache und Fachwörter.
- `/volume1/docker/Agent-SIP/logs/sip-ai.log` – rotierende Logdatei; `docker logs -f sip-ai` für Container-Logs.

**Keine Zugangsdaten ins öffentliche GitHub-Repository committen.** Die echte JSON-Konfiguration bleibt lokal.

## Welche Container-Architektur wird gebaut?

GitHub Actions erzeugt unter `main` ein Multi-Plattform-Image für `linux/amd64` und `linux/arm64` und veröffentlicht es als `ghcr.io/frankdoersam/sip_ai:latest` sowie mit Commit-SHA-Tag. Pull Requests werden nur gebaut, nicht veröffentlicht.

## FRITZ!Box-Einstellungen

FRITZ!Box → **Telefonie → Telefoniegeräte → Neues Gerät → IP-Telefon (LAN/WLAN)**. Eingehende Rufnummer zuordnen. SIP-Benutzername und SIP-Passwort in der JSON eintragen. Im LAN STUN deaktiviert; G.722 bevorzugt, PCMA/PCMU Fallback. Tatsächlicher G.722-Support des in Pipecat gebündelten Baresip ist noch zu testen.

## Laufzeit und Teststatus

Der offizielle Pipecat-SIP-Dial-in-Runner ist zunächst auf einen Anruf pro Sitzung ausgerichtet. Docker startet den Container nach normalem Ende möglicherweise nicht immer neu; für mehrere aufeinanderfolgende Gespräche muss ein Dauer-Runner noch getestet bzw. ergänzt werden. Ein erfolgreicher GitHub-Actions-Build ist **kein Beweis** für vollständige Funktion an der FRITZ!Box.

## Fehlerbehebung

```sh
docker logs --tail 200 sip-ai
docker image ls | grep sip_ai
docker ps --filter name=sip-ai
```

Wenn `docker compose` auf der Synology fehlt, Container Manager / Compose-Plugin aktualisieren.

## Quellen

- [Pipecat SIP Dial-in-Beispiel](https://github.com/pipecat-ai/pipecat-examples/tree/main/sip/dial-in)
- [Gemini Live Pipecat](https://docs.pipecat.ai/pipecat/features/gemini-live)
