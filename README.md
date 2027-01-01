# dashboard-raspi

![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.12-blue.svg)
![React](https://img.shields.io/badge/react-18-61dafb.svg)
![TypeScript](https://img.shields.io/badge/typescript-5-3178c6.svg)

Dashboard personale per monitorare e gestire più Raspberry Pi via VPN, sviluppata con FastAPI + React.

> Il progetto è pensato per gestire più luoghi (es. appartamenti), ciascuno con uno o più Raspberry Pi connessi tramite Tailscale. Consente di monitorare lo stato dei device, raccogliere metriche di sistema, eseguire comandi remoti e aprire una shell web interattiva — tutto da un'unica interfaccia.

## Indice

- [Stato del progetto](#stato-del-progetto)
- [Funzionalità](#funzionalità)
- [Stack](#stack)
- [Struttura del progetto](#struttura-del-progetto)
- [Avvio rapido (Docker)](#avvio-rapido-docker)
- [Esecuzione locale (senza Docker)](#esecuzione-locale-senza-docker)
- [Deploy su Raspberry (LAN / Tailscale)](#deploy-su-raspberry-lan--tailscale)
- [Configurazione](#configurazione)
- [Sicurezza](#sicurezza)
- [Migrazione a PostgreSQL](#migrazione-a-postgresql)
- [Test (backend)](#test-backend)
- [Changelog](#changelog)
- [Licenza](#licenza)
- [File sensibili — cosa non finisce su GitHub](#file-sensibili--cosa-non-finisce-su-github)

---

## Stato del progetto

Lo stato evolutivo del progetto (feature completate, milestone, voci in `Unreleased`) è tracciato in [CHANGELOG.md](CHANGELOG.md); le milestone pianificate sono in [docs/ROADMAP.md](docs/ROADMAP.md).

Documenti di riferimento rapido:

- `docs/DEPLOYMENT.md` (deploy, rete, CORS)
- `docs/ROADMAP.md` (milestone future)
- `docs/VERSIONING.md` (Conventional Commits, SemVer, release)
- `docs/MILESTONE_WORKFLOW.md` (guida flusso milestone per developer) **← LEGGI QUESTO PRIMA DI FARE PR**
- `CHANGELOG.md` (stato evolutivo e voci Unreleased)

---

## Funzionalità

- Stato online/offline in tempo reale con check TCP e latenza
- Raccolta metriche SSH: CPU, RAM, disco, temperatura, uptime, load average, ventola CPU (RPM/modalita')
- Trend recente delle metriche integrato nelle card `Prestazioni` del dettaglio device
- Alert configurabili (temperatura, disco, RAM, CPU, offline, riavvio) con auto-risoluzione
- Comandi remoti sicuri: reboot, shutdown, aggiornamenti, restart servizi, cambio modalita' ventola (PWM/FIXED)
- Azioni rapide aggiorna/riavvia/spegni direttamente dalla card device (overview e pagina luogo), con conferma inline a due passaggi
- Comandi Tailscale da UI: annuncio exit node e/o subnet routes via `tailscale set` (visibile se `tailscaled.service` monitorato)
- Backup e ripristino nodo Mysterium da UI: download .zip keystore + restore (visibile se `mysterium-node.service` monitorato)
- Stato e log dei servizi systemd (read-only) con azioni rapide contestuali (log/start/stop/restart/rimozione)
- Gestione servizi monitorati da UI: aggiunta/rimozione servizi persistita in `config/devices.yaml` (admin-only, conferma modale)
- Suggestion servizi systemd disponibili da host remoto (`/api/devices/{id}/services/available`)
- Audit log completo di ogni comando eseguito
- Autenticazione JWT con login locale (bcrypt)
- Shell web interattiva admin-only (WebSocket + SSH PTY, xterm.js)
- Esportazione CSV delle metriche dal box `Prestazioni`
- Aggiunta di nuovi device dalla dashboard (persistiti in `config/devices.yaml`)
- Dark mode con toggle sun/moon in fondo alla sidebar, stato persistito in localStorage
- Menu utente (dropdown) in alto a destra: cambio password e logout accessibili ad ogni utente
- Cambio password: `POST /auth/change-password` con verifica vecchia password, hashing bcrypt della nuova
- Timeline attività, badge VPN/latenza
- Contatore eventi ultime 24h e azione `Svuota eventi` contestuale (solo admin)
- Badge di navigazione per alert ed eventi, filtrati per contesto (tutti i device/luogo/device) con refresh automatico ogni 60s
- Feedback operativi con toast auto-dismiss (stesso pattern della sezione eventi)
- Interfaccia responsive mobile-first: navigazione a drawer, griglie e grafici adattivi, tabelle anti-overflow
- Deploy con Docker Compose o esecuzione locale (script PowerShell incluso)
- Script di deploy sul Raspberry (Docker o nativo systemd) via Tailscale o LAN — vedi [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)

---

## Stack

| Livello   | Tecnologia |
|-----------|-----------|
| Backend   | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, APScheduler, Paramiko |
| Frontend  | React 18, TypeScript, Vite, Tailwind CSS, React Router, Recharts |
| Database  | SQLite (migrabile a PostgreSQL cambiando solo `DATABASE_URL`) |
| Deploy    | Docker Compose (backend + frontend Nginx); script deploy Docker/nativo per Raspberry ([docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)) |

---

## Struttura del progetto

```
dashboard-raspi/
  backend/
    app/
      main.py            # entry point FastAPI
      api/               # router: read-only, commands, auth, health
      core/              # config, logging, security
      db/                # engine, sessione, init schema
      models/            # modelli ORM (users, devices, metrics, ...)
      schemas/           # modelli Pydantic
      services/          # logica applicativa
      ssh/               # client SSH + allowlist comandi
      scheduler/         # scheduler raccolta metriche
    tests/
    requirements.txt
    Dockerfile
  frontend/
    src/
      components/
      pages/
      services/          # client API tipizzato
      hooks/
      types/
    package.json
    Dockerfile
  config/
    devices.example.yaml # template versionato
    devices.yaml         # configurazione reale (ignorato da git)
  secrets/ssh/           # chiavi SSH private (mai committare)
  scripts/               # deploy.sh + lib (deploy Docker/nativo)
  deploy/                # deploy.env.example + template systemd
  docs/
    DEPLOYMENT.md        # guida deploy e accesso LAN/Tailscale
    ROADMAP.md           # roadmap funzionale per milestone
    VERSIONING.md        # convenzione commit/versioni/release
  docker-compose.yml
  .env.example
```

---

## Avvio rapido (Docker)

### 1. Prerequisiti

- Docker + Docker Compose

### 2. Configura le variabili d'ambiente

```bash
cp .env.example .env          # Linux/macOS
copy .env.example .env        # Windows
```

Modifica `.env` impostando almeno:

- **`JWT_SECRET_KEY`** — genera un secret casuale robusto:
  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```
- **`ADMIN_PASSWORD`** — password dell'utente admin (creato una sola volta al primo avvio).

### 3. Configura i device

```bash
cp config/devices.example.yaml config/devices.yaml      # Linux/macOS
copy config\devices.example.yaml config\devices.yaml    # Windows
```

Cerca i marcatori `# MODIFICA QUI` e imposta `ip_vpn`, `hostname`, `ssh.username`, `ssh.port`, `ssh.key_path` e i servizi systemd da monitorare per ogni device.

### 4. Inserisci le chiavi SSH

Copia le chiavi SSH private in `secrets/ssh/` (vedi `secrets/ssh/README.md`) e imposta i permessi a `600`.

### 5. Avvia

```bash
docker compose up --build
```

- **Backend**: <http://localhost:8000> — API docs su `/docs`, health su `/api/health`
- **Frontend**: <http://localhost:8080>

> **Primo accesso**: usa `ADMIN_USERNAME` / `ADMIN_PASSWORD` dal file `.env`.

---

## Esecuzione locale (senza Docker)

Usa questa modalità se Docker non è disponibile.

### Prerequisiti

- **Python 3.12** — obbligatorio.
- **Node.js 20 LTS** + npm.
- (Per metriche reali) VPN attiva + chiavi SSH in `secrets/ssh/`.

Gli script di avvio possono installare automaticamente le dipendenze mancanti (vedi sotto).

### Avvio con script — Windows (PowerShell)

```powershell
.\run-local.ps1                  # prima esecuzione: crea venv, installa dipendenze, avvia
.\run-local.ps1 -SkipInstall     # avvii successivi: più veloce
.\run-local.ps1 -BackendPort 8001 -FrontendPort 5174
```

Lo script apre due finestre PowerShell (backend e frontend). Se le dipendenze non sono installate:

```powershell
.\run-local.ps1 -InstallPython             # installa Python 3.12 via winget
.\run-local.ps1 -InstallNode               # installa Node.js LTS via winget
.\run-local.ps1 -InstallPython -InstallNode   # entrambi in un colpo solo
```

**Login locale**: `admin` / `admin` (impostato dallo script per sviluppo).

Se PowerShell blocca l'esecuzione degli script:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

### Avvio con script — Linux / macOS (Bash)

```bash
chmod +x run-local.sh            # solo la prima volta
./run-local.sh                   # prima esecuzione: crea venv, installa dipendenze, avvia
./run-local.sh --skip-install    # avvii successivi: più veloce
./run-local.sh --backend-port 8001 --frontend-port 5174
```

Lo script avvia backend e frontend in background nella stessa sessione; Ctrl+C li ferma entrambi. Se le dipendenze non sono installate:

```bash
./run-local.sh --install-python            # installa Python 3.12 (apt/dnf/brew)
./run-local.sh --install-node              # installa Node.js LTS via nvm
./run-local.sh --install-python --install-node   # entrambi in un colpo solo
```

> `--install-python` usa il gestore di pacchetti di sistema (`apt` su Ubuntu/Debian, `dnf` su Fedora, `brew` su macOS).  
> `--install-node` installa [nvm](https://github.com/nvm-sh/nvm) se assente, poi installa l'LTS corrente con `nvm install --lts`.

**Login locale**: `admin` / `admin` (impostato dallo script per sviluppo).

### Avvio manuale

**Backend** (terminale 1):

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Crea `backend/.env` con i percorsi locali:

```dotenv
DATABASE_URL="sqlite:///./raspberry_dashboard.db"
DEVICES_CONFIG_PATH="..\config\devices.yaml"
SSH_KEYS_DIR="..\secrets\ssh"
CORS_ORIGINS="http://localhost:5173"
JWT_SECRET_KEY="un_valore_casuale_qualsiasi_per_sviluppo"
```

```powershell
uvicorn app.main:app --reload --port 8000
```

**Frontend** (terminale 2):

```powershell
cd frontend
npm install
npm run dev
```

Frontend su <http://localhost:5173>.

Nota sviluppo locale: `run-local.ps1` genera un `JWT_SECRET_KEY` casuale se non già impostato. Dopo ogni riavvio del backend, eventuali token JWT salvati nel browser diventano invalidi e il frontend può ricevere `401` finché non si effettua un nuovo login.

---

## Deploy su Raspberry (LAN / Tailscale)

Per distribuire la dashboard su un Raspberry Pi raggiungibile via **Tailscale** o
**rete locale** sono inclusi script di deploy generici (nessun dato personale
viene committato):

```bash
cp deploy/deploy.env.example deploy/deploy.env   # poi personalizza host/porte
./scripts/deploy.sh --mode docker --dry-run      # prova a secco
./scripts/deploy.sh --mode docker                # deploy con Docker Compose
./scripts/deploy.sh --mode native                # deploy nativo con systemd
```

Guida completa (binding `0.0.0.0`, nginx proxy, CORS, firewall, accesso
LAN e Tailscale/MagicDNS): **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**.

In alternativa, `.github/workflows/deploy.yml` esegue lo stesso deploy da un
runner GitHub connesso alla tailnet privata (trigger manuale, setup in
[docs/DEPLOYMENT.md §16](docs/DEPLOYMENT.md#16-deploy-da-github-actions-via-tailscale)).

Note pratiche per il deploy `native`:

- su **Windows** puoi lanciare gli script da **Git Bash**; se `rsync` non e'
  affidabile, il deploy usa automaticamente un fallback `tar+ssh`
- `SERVICE_USER` in `deploy.env` deve essere un utente gia' esistente sul Raspberry
- il deploy `native` richiede `sudo` non interattivo almeno per `install` e
  `systemctl`
- se servi il frontend con `nginx` da un path sotto `/home/<utente>`, assicurati
  che il web server possa attraversare la home oppure usa un path fuori da `/home`
- il repo include un template `nginx` in `deploy/nginx/dashboard-raspi.conf`

---

## Configurazione

### `config/devices.yaml`

Struttura dei luoghi e dei device. È ignorato da git (usa `devices.example.yaml` come template).

Campi principali per ogni device:

| Campo | Descrizione |
|-------|-------------|
| `ip_vpn` | IP VPN reale del Raspberry |
| `hostname` | Hostname del device |
| `ssh.username` | Utente SSH |
| `ssh.port` | Porta SSH (default `22`) |
| `ssh.key_path` | Path della chiave privata in `secrets/ssh/` |
| `services` | Servizi systemd da monitorare |
| `thresholds` | Soglie alert per device (opzionale, sovrascrive i globali) |

**Soglie alert globali** (sezione `thresholds` del file):

| Soglia | Default | Alert |
|--------|---------|-------|
| `temperature_celsius` | 70 | Temperatura CPU troppo alta |
| `disk_percent` | 85 | Disco quasi pieno |
| `ram_percent` | 85 | RAM elevata |
| `cpu_percent` | 90 | CPU elevata |
| `offline_after_failures` | 3 | Device offline dopo N check falliti |

### File `.env`

| Modalità | Percorso | Come crearlo |
|----------|----------|--------------|
| Docker | `dashboard-raspi/.env` | `cp .env.example .env` |
| Locale | `backend/.env` | `cp .env.example backend/.env` |

---

## Sicurezza

- **Nessuna password SSH**: solo autenticazione a chiave; le chiavi stanno in `secrets/ssh/` (gitignored) e sono montate in sola lettura nel container.
- **Allowlist comandi** (`backend/app/ssh/allowlist.py`): nessun comando arbitrario viene eseguito sui Raspberry; ogni comando deve essere esplicitamente dichiarato nell'allowlist.
- **Separazione endpoint**: read-only (GET) separati dagli endpoint di comando.
- **Conferma obbligatoria**: i comandi distruttivi richiedono `confirm: true` e una modale di conferma lato UI.
- **Audit log**: ogni tentativo di comando viene registrato in `command_audit_logs`.
- **Comandi remoti admin-only** (riavvio, spegnimento, pacchetti, servizi, Tailscale, ventola, Mysterium): gli altri utenti non vedono i pulsanti e ricevono 403 dall'API.
- **Shell web admin-only**: è l'unica eccezione all'allowlist — riservata agli admin, disattivabile con `SHELL_ENABLED=false`, con rate limit, limite sessioni, timeout e audit dedicato.
- **Segreti via env**: JWT secret, password admin e path chiavi provengono sempre da `.env`.
- **Svuotamento eventi admin-only**: `DELETE /api/events` (scope globale/luogo/device) consentito solo agli amministratori.

### Eventi contestuali (overview/luogo/device)

- `GET /api/events?limit=<n>&device_id=<id>&luogo_id=<id>&since_hours=<h>`
- `GET /api/events/count?device_id=<id>&luogo_id=<id>&since_hours=<h>` (default `24`)
- `DELETE /api/events?device_id=<id>&luogo_id=<id>` (admin-only)

### Storico metriche

- `GET /api/devices/{id}/metrics/trend?hours=<h>`: medie a intervalli regolari (circa 300 punti) sulle ultime `h` ore; i periodi senza raccolte hanno valori nulli. Usato dalla sezione "Storico" (24 ore, 7 giorni, 30 giorni), nascosta finché un admin non la attiva in Impostazioni → "Storico metriche". Le metriche vengono raccolte comunque.
- `GET /api/devices/{id}/metrics/export.csv?limit=<n>`: le `n` righe più recenti (default e massimo `10000`).

Le metriche più vecchie di 12 mesi vengono eliminate automaticamente.

### Notifiche Telegram (facoltative)

Nuovi alert e alert risolti possono arrivare su Telegram. Si configurano in Impostazioni → "Notifiche Telegram" (solo admin), senza riavvio. In alternativa si possono usare le variabili nel `.env`, valide finché non salvi dalla pagina:

| Campo | Variabile `.env` | Descrizione |
|-------|------------------|-------------|
| Token del bot | `TELEGRAM_BOT_TOKEN` | Token del bot creato con @BotFather |
| Chat id | `TELEGRAM_CHAT_ID` | Id della chat che riceve i messaggi (`message.chat.id` in `https://api.telegram.org/bot<TOKEN>/getUpdates`, dopo aver scritto al bot) |

Per salvare il token dalla pagina serve `SETTINGS_ENCRYPTION_KEY` nel `.env` (poi riavvia il backend):

```bash
python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
```

Con questa chiave il token viene cifrato nel database; l'API non lo restituisce mai. Se cambi o perdi la chiave devi reinserire il token. Non conservare `.env` e database nello stesso backup: insieme permettono di decifrarlo.

 Per verificare l'invio usa "Invia notifica di prova". I device con alert silenziati non inviano notifiche. Se Telegram non è raggiungibile l'invio viene ritentato al ciclo successivo. Se si ferma il Raspberry che ospita la dashboard non parte alcuna notifica: per quel caso serve un controllo esterno.

### Configurazione sudoers richiesta sui Raspberry

I comandi privilegiati assumono una configurazione **sudo NOPASSWD ristretta**. Crea `/etc/sudoers.d/dashboard-raspi` sul Raspberry (con `sudo visudo -f /etc/sudoers.d/dashboard-raspi`), sostituendo `pi` con l'utente SSH effettivo:

Prima installa l'helper per il controllo ventola (una sola volta):

```bash
sudo install -m 0755 deploy/scripts/dashboard-fan-control.sh /usr/local/sbin/dashboard-fan-control
```

L'helper rileva da solo l'interfaccia PWM disponibile (hwmon o, in fallback, `/sys/class/pwm`) — vedi `AGENTS.md` § Note operative per i dettagli e i limiti (modalita' automatica non disponibile in fallback). Su Raspberry Pi OS/Pi5 non serve altro; su **Ubuntu su Pi4** serve anche abilitare l'overlay corretto in `/boot/firmware/config.txt`, perche' il pacchetto firmware non include `dtoverlay=pwm-fan`:

```bash
echo 'dtoverlay=pwm' | sudo tee -a /boot/firmware/config.txt
sudo reboot
```

```sudoers
# Alimentazione
pi ALL=(root) NOPASSWD: /sbin/reboot
pi ALL=(root) NOPASSWD: /sbin/shutdown -h now

# Aggiornamenti di sistema
pi ALL=(root) NOPASSWD: /usr/bin/apt-get update
pi ALL=(root) NOPASSWD: /usr/bin/apt-get -y upgrade
pi ALL=(root) NOPASSWD: /usr/bin/apt-get -s upgrade

# Consente il passaggio di DEBIAN_FRONTEND al solo comando di upgrade: senza,
# domande debconf (es. charset console-setup, layout tastiera) restano in attesa
# di un input che non arriva mai su una sessione SSH non interattiva, bloccando
# il lock dpkg a tempo indeterminato.
Cmnd_Alias DASHBOARD_APT_UPGRADE = /usr/bin/apt-get -y upgrade
Defaults!DASHBOARD_APT_UPGRADE env_keep += "DEBIAN_FRONTEND"

# Restart servizi (solo quelli che intendi gestire)
pi ALL=(root) NOPASSWD: /bin/systemctl start ssh
pi ALL=(root) NOPASSWD: /bin/systemctl stop ssh
pi ALL=(root) NOPASSWD: /bin/systemctl restart ssh
pi ALL=(root) NOPASSWD: /bin/systemctl start cron
pi ALL=(root) NOPASSWD: /bin/systemctl stop cron
pi ALL=(root) NOPASSWD: /bin/systemctl restart cron

# Tailscale
pi ALL=(root) NOPASSWD: /usr/bin/tailscale set *

# Mysterium Node (installazione nativa — devices con myst_docker: false/assente)
pi ALL=(root) NOPASSWD: /bin/systemctl start mysterium-node
pi ALL=(root) NOPASSWD: /bin/systemctl stop mysterium-node
pi ALL=(root) NOPASSWD: /bin/systemctl restart mysterium-node

# Mysterium Node (containerizzato Docker — SOLO devices con myst_docker: true)
pi ALL=(root) NOPASSWD: /usr/bin/docker start myst
pi ALL=(root) NOPASSWD: /usr/bin/docker stop myst
pi ALL=(root) NOPASSWD: /usr/bin/docker restart myst
pi ALL=(root) NOPASSWD: /usr/bin/docker pull mysteriumnetwork/myst\:latest
pi ALL=(root) NOPASSWD: /usr/bin/docker rm -f myst
pi ALL=(root) NOPASSWD: /usr/bin/docker run -d --name myst *

# Backup/restore Mysterium (identico nativo o Docker: stessa data-dir, bind-mount se Docker)
pi ALL=(root) NOPASSWD: /usr/bin/tar -czf - -C /var/lib/mysterium-node .
pi ALL=(root) NOPASSWD: /usr/bin/tar -xzf - -C /var/lib/mysterium-node
pi ALL=(root) NOPASSWD: /usr/bin/chown -R mysterium-node /var/lib/mysterium-node

# Ventola CPU (helper dedicato)
pi ALL=(root) NOPASSWD: /usr/local/sbin/dashboard-fan-control pwm
pi ALL=(root) NOPASSWD: /usr/local/sbin/dashboard-fan-control fixed *
```

Aggiungi le righe Docker solo sui device con `myst_docker: true` in `devices.yaml` (vedi `AGENTS.md`); sugli altri device native bastano le righe `systemctl`.

`systemctl is-active` e `journalctl` **non** richiedono sudo. Valida con `sudo visudo -c`.

Se compare l'errore:

```text
sudo: a terminal is required to read the password
sudo: a password is required
```

significa che manca la regola NOPASSWD per il comando richiesto. Verifica con:

```bash
sudo -n -l -U pi | grep dashboard-fan-control
```

> I percorsi assoluti nelle regole sudoers devono corrispondere esattamente a quelli in `backend/app/ssh/allowlist.py`. Su Ubuntu recente `/bin` e `/sbin` sono symlink verso `/usr/bin`/`/usr/sbin`: verifica con `sudo -n -l`.

---

## Shell web interattiva (solo admin)

Dal dettaglio device, un utente admin può aprire una shell interattiva sul Raspberry direttamente dal browser (xterm.js via WebSocket → SSH PTY).

- **Endpoint**: `WS /api/ws/devices/{id}/shell?cols=<n>&rows=<n>`
- **Autenticazione**: JWT nei sotto-protocolli WebSocket (`Sec-WebSocket-Protocol: bearer, <JWT>`), perché i WebSocket del browser non inviano l'header `Authorization`. Non è accettato nell'URL, che finirebbe in chiaro nei log; l'accesso richiede `is_admin`.
- **Protocollo**: il client invia JSON `{"type":"input","data":"…"}` e `{"type":"resize","cols":n,"rows":n}`; il server risponde con frame binari (output terminale).

### Variabili d'ambiente

| Variabile | Default | Descrizione |
|-----------|---------|-------------|
| `SHELL_ENABLED` | `true` | Abilita/disabilita globalmente la shell web |
| `SHELL_SESSION_TIMEOUT_SECONDS` | `1800` | Durata massima di una sessione |
| `SHELL_IDLE_TIMEOUT_SECONDS` | `300` | Chiusura automatica dopo inattività |
| `SHELL_MAX_SESSIONS` | `3` | Sessioni concorrenti massime |
| `SHELL_RATE_LIMIT_PER_MINUTE` | `5` | Aperture al minuto per utente |
| `VITE_API_WS_URL` | *(derivato)* | Override URL WebSocket; se assente, derivato dall'host corrente della pagina (`ws`/`wss`) |

### Proxy WebSocket (Docker / nginx)

```nginx
location /api/ws/ {
    proxy_pass http://backend:8000;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_read_timeout 3600s;
}
```

---

## Migrazione a PostgreSQL

Il codice usa SQLAlchemy con `DATABASE_URL`. Per passare a Postgres:

1. Imposta in `.env`:
   ```dotenv
   DATABASE_URL="postgresql+psycopg://user:password@db:5432/raspberry_dashboard"
   ```
2. Aggiungi un servizio `db: postgres` in `docker-compose.yml`.

Nessuna modifica al codice applicativo è richiesta.

---

## Test (backend)

```bash
cd backend
pip install -r requirements.txt
pytest
```

---

## Changelog

Vedi [CHANGELOG.md](CHANGELOG.md) per il dettaglio delle funzionalità aggiunte in ogni fase di sviluppo.

---

## Licenza

Distribuito con licenza [MIT](LICENSE).

---

## File sensibili — cosa non finisce su GitHub

| File / cartella | Motivo |
|---|---|
| `.env`, `*.env` | Segreti: `JWT_SECRET_KEY`, `ADMIN_PASSWORD`, `SETTINGS_ENCRYPTION_KEY`, ecc. |
| `secrets/ssh/id_*`, `*.key`, `*.pem` | Chiavi SSH private dei Raspberry |
| `config/devices.yaml` | IP/hostname reali (usa `devices.example.yaml`) |
| `*.db`, `*.sqlite*`, `data/` | Database con utenti e audit |
| `.venv/`, `__pycache__/`, `node_modules/`, `dist/` | Ambienti e build locali |

I file template versionati sono: `.env.example`, `config/devices.example.yaml`, `secrets/ssh/README.md`.
