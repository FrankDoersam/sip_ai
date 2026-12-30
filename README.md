# sip_ai – FRITZ!Box 7590 AX + Pipecat + Gemini Live

Schlanker SIP-Telefonassistent ohne Asterisk, LiveKit, Browser-Dashboard oder eigene SIP/RTP-Implementierung.

**Status:** Implementierungsbasis / noch **nicht** an einer echten FRITZ!Box 7590 AX getestet. Native G.722-Verfügbarkeit, Modelle und Docker-Wheel-Kompatibilität müssen im Zielsystem überprüft werden.

## Voraussetzungen
- Linux-Docker-Host im selben LAN wie die FRITZ!Box (Docker Host Networking).
- FRITZ!Box 7590 AX: **Telefonie → Telefoniegeräte → Neues Gerät → Telefon (mit und ohne Anrufbeantworter) → LAN/WLAN (IP-Telefon)**. Eingehende Rufnummer zuordnen und Benutzername/Passwort notieren. Typisch ist eine Kennung wie **620**; tatsächlichen Wert aus der Box übernehmen.
- Google AI Studio API-Key mit Gemini-Live-Zugriff. Die ChatGPT- oder Gemini-Web-Abos decken API-Kosten nicht ab.
- Die Box muss vom Docker-Host unter ihrer tatsächlichen LAN-IP erreichbar sein.

## Einrichtung
```bash
git clone https://github.com/FrankDoersam/sip_ai.git
cd sip_ai
cp config/config.example.json config/config.json
# config/config.json bearbeiten: sip.host / username / password / gemini.api_key
chmod 600 config/config.json
mkdir -p logs
docker compose up -d --build
docker compose logs -f
```

**Achtung:** Im öffentlichen GitHub-Repository niemals reale Zugangsdaten eintragen oder committen. `config/config.json` ist in `.gitignore` und `.dockerignore` ausgeschlossen und wird nur als lokales, read-only Volume eingebunden. Für Produktion idealerweise Docker Secrets / Secret Store statt Klartext nutzen.

## Konfigurationsdateien
- `config/config.json` – lokal, nicht im Git (SIP/IP/User/Passwort, Gemini API-Key, Stimme, Modell, Codecs).
- `config/config.example.json` – öffentliche Vorlage mit Platzhaltern.
- `config/system_prompt.txt` – jederzeit editierbarer deutscher Systemprompt.
- `logs/sip-ai.log` – persistente rotierende Textlogs. Keine vollständigen SIP-Traces standardmäßig: diese könnten Authentifizierungsinformationen enthalten.

Die Umgebungsvariablen werden aus der JSON-Datei **vor** Initialisierung des Pipecat-Runners erzeugt.

## HD-Audio
Die Codec-Reihenfolge ist G.722, dann PCMA, dann PCMU. Sie wird über das offiziell unterstützte `SIP_AUDIO_CODECS` weitergegeben. Falls die installierte baresip-Version G.722 nicht enthält, ist ein Fallback oder alternativer baresip-Build nötig. G.722 ist im SDP als 8000 signalisiert, obwohl 16 kHz Audio dekodiert wird. Die exakten Codec-Strings im JSON sind Zielwerte und sollten anhand der tatsächlichen `baresip-python`-Installation geprüft werden.

Gemini Live benötigt PCM in 16 kHz Eingang und liefert typischerweise 24 kHz Ausgabe; Pipecat resampelt zum SIP-Codec. 24 kHz generierte Sprache lässt sich auf einer 16-kHz-G.722-Strecke nicht mit 24 kHz Bandbreite übertragen.

### Gesprächsannahme / Laufzeit
Startet über Pipecat `-t sip -d` für direkte Registrierung und automatisch beantwortete eingehende Gespräche. Der zugrunde liegende offizielle **Dial-in-Beispielbot ist ein One-Call-Runner**. Der Container kann durch `restart: unless-stopped` neu starten; automatischer sauberer Betrieb über mehrere Gespräche, parallele Anrufe und Registrierung über Netzwerkausfälle hinweg ist noch nicht getestet. Der erste Funktionscheck ist die SIP-Registrierung mit einem anschließenden Anruf und einem zweiten Anruf nach dem Hangup.

## Logs
```bash
docker compose logs -f
tail -f logs/sip-ai.log
```
Logrotation 10 MB, Aufbewahrung 7 Tage; über JSON änderbar. Keine Audioaufzeichnung.

## Troubleshooting
- **403/401:** SIP-Gerätezugang in FRITZ!Box, Login und Kennwort kontrollieren.
- **Kein eingehender Anruf:** Zugeordnete Rufnummer in FRITZ!Box prüfen.
- **Kein Ton:** Host-Netzwerk, lokale Firewall, Codec-Aushandlung, RTP-Portbereich und `SIP_AUDIO_CODECS` prüfen.
- **G.722 nicht verfügbar:** G.722 testweise aus der Codec-Liste entfernen, PCMA probieren, dann nativen Codec-Build untersuchen.
- **Langsame Antwort:** Gemini-Modell/Google-Kontingent und LAN-Verzögerung prüfen.

## Referenzen
- [Offizielles Pipecat SIP Dial-in-Beispiel](https://github.com/pipecat-ai/pipecat-examples/tree/main/sip/dial-in)
- [Gemini Live in Pipecat](https://docs.pipecat.ai/pipecat/features/gemini-live)
- [Pipecat Releases](https://github.com/pipecat-ai/pipecat/releases)

## Lizenzhinweis
Dieses Projekt verwendet Pipecat mit BSD-2-Clause-Lizenz. Für native Bibliotheken gelten deren jeweilige Lizenzen.
