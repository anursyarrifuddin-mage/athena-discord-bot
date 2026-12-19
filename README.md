<p align="center">
  <img src="athenaa/logo.png" alt="Athenaa Logo" width="128" />
</p>

<h1 align="center">Athenaa — All-in-One Discord Bot &amp; Real-Time Web Console</h1>

<p align="center">
  <strong>Versi 1.6</strong> &middot; Python 3.10–3.12 (<code>discord.py</code> + FastAPI + SQLite) &middot; Palet <em>Obsidian Amethyst</em> (<code>#4C2365</code> &middot; <code>#7F5D99</code> &middot; <code>#9E7EB5</code> &middot; <code>#C4A4DA</code>)
</p>

---

## Ringkasan Proyek

**Athenaa** adalah bot Discord multifungsi sekaligus Web Console real-time ([bot.athenaa.my.id](https://bot.athenaa.my.id)) yang dirancang untuk berjalan stabil sebagai *single-instance* pada **Panel Pterodactyl**, **VPS Linux (Ubuntu/Debian)**, maupun lingkungan **lokal**.

### Fitur Utama v1.6
* **High-Stability Audio Engine:** Unduhan lokal penuh (*On-Demand Full Local Download*), *Fast Direct Chunked HTTP Range* (8 MB), *Dual-Lane Multi-Server Queue*, dukungan Voice DAVE E2EE (`davey>=0.1.6,<0.2.0`), live progress bar embed otomatis, DSP filter real-time (`/filter`), lirik sinkron LRCLIB (`/lyrics`), Mode 24/7, Server Music Wrapped (`/wrapped`), dan Voice Quiz (`/tebaklagu`, `+35 EXP`).
* **All-in-One Command Suite (61/100 Slot Global Discord — 160 Slash Command + `@Athena ingetin`):**
  * **54 Top-Level Commands:** Musik, DSP, Akademik/Waskita LMS, Pomodoro, Leveling, AFK, AI `@Athena`, Reminders, & Diagnostik.
  * **7 Command Groups (106 Subcommands):**
    * `/util` *(18)* — utilitas server, profil, warna, gradien, QR, cuaca, dan konversi unit.
    * `/dev` *(16)* — encoding/decoding, hash, UUID, JSON, regex, kalkulator aman AST, password, HTTP status.
    * `/fun` *(16)* — polling interaktif, 8ball, dadu, ship, truth/dare, kutipan, fakta, dan lelucon.
    * `/games` *(10)* — minigame PvP & multiplayer race berhadiah EXP (`rps`, `tictactoe`, `blackjack`, `trivia`, `guess`, `scramble`, `math`, `hangman`, `typing`, `memory`).
    * `/social` *(25/25)* — 23 aksi GIF NEKOSBEST (termasuk **Pet-Pet GIF tangan manusia asli** di `/social pat` via `pet-pet-gif`), tombol balas balik khusus target (`SocialReplyBackView`), **counter interaksi tersimpan di SQLite** (tampil di footer embed & `/social profile`), serta sistem reputasi harian (`/social rep`).
    * `/emote` *(13)* — grup terpisah untuk ekspresi GIF solo NEKOSBEST (`facepalm`, `pout`, `stare`, `angry`, `laugh`, `shrug`, `salute`, `sleep`, `yawn`, `lurk`, `sip`, `tableflip`, `thumbsup`).
    * `/info` *(8)* — pencarian cepat Wikipedia, kamus, terjemahan, GitHub, npm, PyPI, anime (Jikan), dan harga kripto live.
* **Web Console & Rute Publik:**
  * `/` (`302` ke `/home`), `/home` (landing page + Lenis/GSAP), `/commands` (katalog interaktif 161 perintah + Command Builder), `/console` (WebSocket real-time + Discord OAuth2), `/crypto` (Crypto Lab multi-tahap 18 cipher klasik & modern), halaman `404` kustom, `/invite`, `/api/public/stats`, `/api/public/commands`, `/healthz`, dan `/readyz`.

---

## Struktur Repositori

Source pengembangan frontend (`frontend/`) dipisahkan secara bersih dari runtime produksi Python (`athenaa/`) agar ukuran paket deploy Pterodactyl tetap ringkas dan aman diunggah ke GitHub:

```text
.
├── .gitignore
├── README.md
├── start.sh                          # Entrypoint root (delegasi ke athenaa/start.sh)
├── athenaa/                          # Runtime produksi Python (Pterodactyl / VPS / Lokal)
│   ├── .env.example                  # Template konfigurasi aman (bebas kredensial asli)
│   ├── requirements.txt              # Dependensi Python terverifikasi
│   ├── start.sh                      # Startup single-instance (Port default 10031)
│   ├── app/
│   │   ├── main.py                   # Entrypoint asyncio Bot Discord + Uvicorn FastAPI
│   │   ├── config.py                 # Konstanta APP_VERSION = "1.6" & loader .env
│   │   ├── database.py               # SQLite Manager + tabel social_interactions
│   │   ├── bot/
│   │   │   ├── client.py             # Bot core & 54 top-level slash commands
│   │   │   ├── helpers.py            # Embed builder (_make_embed), parser & RAM optimizer
│   │   │   ├── views.py              # Komponen UI Discord (/search dropdown)
│   │   │   ├── allinone_commands.py  # Grup /util, /dev, /fun, /games, /info & katalog
│   │   │   └── social_commands.py    # Grup /social (25/25), /emote (13) & SocialReplyBackView
│   │   ├── services/
│   │   │   ├── music_cache.py        # LRUCache, katalog radio & TrackCandidate
│   │   │   ├── music_service.py      # YouTube/Spotify search & Fast Chunked Downloader
│   │   │   ├── queue_service.py      # Manajemen antrean per-server & Host Lock
│   │   │   ├── academy_service.py    # Sinkronisasi Waskita/Moodle .ics & tugas
│   │   │   ├── ai_assistant_service.py
│   │   │   ├── leveling_service.py
│   │   │   ├── lyrics_service.py
│   │   │   └── backup_service.py
│   │   ├── security/validators.py    # Enkripsi, SSRF guard, validasi lampiran & rate limiter
│   │   └── web/
│   │       ├── schemas.py            # Skema validasi Pydantic v1/v2
│   │       ├── routes/public_routes.py # Router /, /home, /commands, /console, /healthz, /readyz
│   │       ├── routes/api.py         # REST API, OAuth2 Discord & WebSocket /ws
│   │       └── static/               # Aset web siap saji (home.html, commands.html, index.html)
│   └── tests/                        # Unit test modular (core, social/emote, release hygiene)
├── frontend/                         # Source pengembangan Vite + React + TypeScript
└── scripts/
    └── pack_release.py               # Validator otomatis & pembuat arsip ZIP rilis
```

---

## Panduan Instalasi & Deployment

### 1. Lingkungan Lokal (Windows / macOS / Linux)

Pastikan **Python 3.10–3.12** dan **FFmpeg** sudah terpasang di sistem (`ffmpeg -version`).

```bash
git clone <url-repositori-anda>
cd athenaa

python3 -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1

pip install -r athenaa/requirements.txt
cp athenaa/.env.example athenaa/.env
```

Isi `DISCORD_TOKEN`, `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, dan kunci acak (`python3 -c "import secrets; print(secrets.token_hex(32))"`) di `athenaa/.env`, lalu jalankan:

```bash
cd athenaa
python3 -m app.main
```

### 2. Server VPS Linux (Ubuntu / Debian)

```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip ffmpeg libopus0
git clone <url-repositori-anda> /opt/athenaa
cd /opt/athenaa

python3 -m venv .venv
source .venv/bin/activate
pip install -r athenaa/requirements.txt
cp athenaa/.env.example athenaa/.env
nano athenaa/.env
```

Jalankan menggunakan `systemd` (1 worker saja agar Gateway Discord tidak ganda):

```ini
[Unit]
Description=Athenaa Discord Bot & Web Console v1.6
After=network.target

[Service]
WorkingDirectory=/opt/athenaa/athenaa
ExecStart=/opt/athenaa/.venv/bin/python -m app.main
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

### 3. Panel Pterodactyl (`/home/container`)

1. Gunakan arsip khusus deploy **`ATHENAA_PTERODACTYL_V151_SAFE_NO_DB.zip`** (bebas `.env`, database `*.db*`, `backups/`, dan kunci privat).
2. Unggah ke File Manager `/home/container` lalu klik **Unarchive** (file `.env` dan `athenaa/data/athenaa.db` eksisting tidak akan tertimpa).
3. Pastikan Startup Command menjalankan `bash start.sh` (port `0.0.0.0:10031`).
4. Setelah bot online dan ada perubahan struktur slash command, jalankan `!sync` di channel Discord (khusus Admin/Owner) agar seluruh **61 slot global** (termasuk `/emote` & 25/25 `/social`) tersinkron di Discord.

---

## Pengujian & Pengemasan Rilis Otomatis

```bash
# Jalankan seluruh unit test
cd athenaa && python3 -m unittest discover -s tests -v

# Validasi keamanan, kompilasi, tes & kemas ulang ZIP GitHub + Pterodactyl
python3 scripts/pack_release.py
```

---

## Catatan Keamanan

* **Jangan pernah** mengunggah file `.env`, database SQLite (`*.db`), atau kunci TLS (`*.key`, `*.pem`) ke repositori publik.
* File `athenaa/.env.example` telah dibersihkan 100% dari kredensial asli.
