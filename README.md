<p align="center">
  <img src="athenaa/logo.png" alt="Athenaa Logo" width="128" />
</p>

<h1 align="center">Athenaa — All-in-One Discord Bot &amp; Real-Time Web Console</h1>

<p align="center">
  <strong>Versi 1.6</strong> &middot; Python 3.10–3.12 (<code>discord.py</code> + FastAPI + SQLite) &middot; React + Vite + TypeScript &middot; Palet <em>Obsidian Amethyst</em> (<code>#4C2365</code> &middot; <code>#7F5D99</code> &middot; <code>#9E7EB5</code> &middot; <code>#C4A4DA</code>)
</p>

<p align="center">
  <a href="https://bot.athenaa.my.id">Live Web Console</a> &middot;
  <a href="https://bot.athenaa.my.id/commands">Daftar Perintah</a> &middot;
  <a href="https://bot.athenaa.my.id/crypto">Crypto Lab</a>
</p>

---

## Ringkasan Proyek

**Athenaa** adalah bot Discord multifungsi sekaligus Web Console real-time ([bot.athenaa.my.id](https://bot.athenaa.my.id)) yang dirancang berjalan stabil sebagai *single-instance* pada **Panel Pterodactyl**, **VPS Linux (Ubuntu/Debian)**, maupun lingkungan **lokal**.

### Fitur Utama v1.6

* **Multi-Stage Crypto Lab (`/crypto`) — Baru di v1.6:**
  * Mendukung **18 algoritma cipher klasik, transposisi/matriks, hingga modern** untuk enkripsi & dekripsi satu tahap maupun *multi-stage pipeline*.
  * Dilengkapi visualisasi interaktif (*Crypto Visualizer*), verifikasi *round-trip decryption*, dan cakupan unit test khusus (`test_crypto_lab.py`).
* **High-Stability Audio Engine:**
  * Ekstraksi audio YouTube modern menggunakan **`yt-dlp[default]` + runtime JS `deno` (`>=2.3.0`)** dengan rotasi profil *player client* otomatis, anti-cache URL `403`, serta dukungan opsional `YTDLP_COOKIES_FILE`.
  * *On-Demand Full Local Download*, *Fast Direct Chunked HTTP Range* (8 MB), *Progressive Local Buffer* untuk track panjang, dan *Dual-Lane Multi-Server Queue*.
  * Dukungan **Discord Voice DAVE E2EE** (`davey>=0.1.6,<0.2.0`), live progress bar embed, DSP filter real-time (`/filter`), lirik sinkron LRCLIB (`/lyrics`), Mode 24/7, Server Music Wrapped (`/wrapped`), dan Voice Quiz (`/tebaklagu`, `+35 EXP`).
* **All-in-One Command Suite (61/100 Slot Global Discord — 160 Slash Command + `@Athena ingetin`):**
  * **54 Top-Level Commands:** Musik, DSP, Akademik/Waskita LMS (auto-sync `.ics`), Pomodoro, Leveling, AFK, AI `@Athena`, Reminders, & Diagnostik.
  * **7 Command Groups (106 Subcommands):**
    * `/util` *(18)* — utilitas server, profil, warna, gradien, QR, cuaca, dan konversi unit.
    * `/dev` *(16)* — encoding/decoding, hash, UUID, JSON, regex, kalkulator aman AST, password, dan HTTP status.
    * `/fun` *(16)* — polling interaktif, 8ball, dadu, ship, truth/dare, kutipan, fakta, dan lelucon.
    * `/games` *(10)* — minigame PvP & multiplayer race berhadiah EXP (`rps`, `tictactoe`, `blackjack`, `trivia`, `guess`, `scramble`, `math`, `hangman`, `typing`, `memory`).
    * `/social` *(25/25)* — 23 aksi GIF NEKOSBEST (termasuk Pet-Pet GIF di `/social pat` via `pet-pet-gif`), tombol balas balik khusus target (`SocialReplyBackView`), counter interaksi tersimpan di SQLite (footer embed & `/social profile`), serta sistem reputasi harian (`/social rep`).
    * `/emote` *(13)* — ekspresi GIF solo NEKOSBEST (`facepalm`, `pout`, `stare`, `angry`, `laugh`, `shrug`, `salute`, `sleep`, `yawn`, `lurk`, `sip`, `tableflip`, `thumbsup`).
    * `/info` *(8)* — pencarian cepat Wikipedia, kamus, terjemahan, GitHub, npm, PyPI, anime (Jikan), dan harga kripto live.
* **Web Console & Rute Publik:**
  * `/` (`302` ke `/home`), `/home` (landing page + Lenis/GSAP), `/commands` (katalog interaktif 161 perintah + Command Builder), `/console` (WebSocket real-time + Discord OAuth2), `/crypto` (Multi-Stage Crypto Lab), halaman `404` kustom, `/invite`, `/api/public/stats`, `/api/public/commands`, `/healthz`, dan `/readyz`.

---

## Struktur Repositori

Runtime produksi Python berada di folder `athenaa/`, sedangkan source frontend Vite + React + TypeScript berada di root untuk keperluan pengembangan dan build aset statis ke `athenaa/app/web/static/`.

```text
.
├── .env.example                      # Template environment root
├── .gitignore                        # Filter file sensitif, cache audio, log, & __pycache__
├── DESIGN.md                         # Panduan desain UI & palet warna
├── README.md
├── start.sh                          # Entrypoint root (delegasi ke athenaa/start.sh)
├── package.json                      # Dependensi & script build frontend (Vite + React + TS)
├── vite.config.ts                    # Konfigurasi Vite
├── tsconfig.json                     # Konfigurasi TypeScript
├── build-crypto.cjs                  # Script build modul frontend Crypto Lab
├── server.ts                         # Dev/preview server TypeScript
├── index.html                        # Entry HTML frontend
├── src/                              # Source React + TypeScript (Console & Crypto Lab)
│   ├── App.tsx
│   ├── components/                   # CryptoView, CryptoVisualizer, Music, Academy, RPG, dll.
│   ├── lib/                          # Aturan domain & unit test frontend
│   ├── types/
│   └── utils/
└── athenaa/                          # Runtime produksi Python (Pterodactyl / VPS / Lokal)
    ├── .env.example                  # Template konfigurasi aman (bebas kredensial asli)
    ├── requirements.txt              # Dependensi Python (discord.py, FastAPI, yt-dlp, deno, davey)
    ├── start.sh                      # Startup single-instance (Port default 10031)
    ├── logo.png
    ├── docs/                         # Dokumentasi audit keamanan & redesain UI
    ├── app/
    │   ├── main.py                   # Entrypoint asyncio Bot Discord + Uvicorn FastAPI
    │   ├── config.py                 # Konstanta APP_VERSION = "1.6" & loader .env
    │   ├── database.py               # SQLite Manager + tabel social_interactions
    │   ├── cli_bridge.py
    │   ├── models/schema.py
    │   ├── bot/
    │   │   ├── client.py             # Bot core & 54 top-level slash commands
    │   │   ├── helpers.py            # Embed builder, parser, & optimasi memori
    │   │   ├── views.py              # Komponen UI Discord (/search dropdown)
    │   │   ├── allinone_commands.py  # Grup /util, /dev, /fun, /games, /info & katalog
    │   │   └── social_commands.py    # Grup /social (25/25), /emote (13) & SocialReplyBackView
    │   ├── services/
    │   │   ├── crypto_service.py     # Engine enkripsi & dekripsi 18 cipher multi-tahap
    │   │   ├── music_cache.py        # LRUCache, katalog radio & TrackCandidate
    │   │   ├── music_service.py      # YouTube/Spotify search, rotasi client & Chunked Downloader
    │   │   ├── queue_service.py      # Manajemen antrean per-server & Host Lock
    │   │   ├── academy_service.py    # Sinkronisasi Waskita/Moodle .ics & pengingat tugas
    │   │   ├── ai_assistant_service.py
    │   │   ├── leveling_service.py
    │   │   ├── lyrics_service.py
    │   │   └── backup_service.py
    │   ├── security/validators.py    # Enkripsi, SSRF guard, validasi lampiran & rate limiter
    │   └── web/
    │       ├── schemas.py            # Skema validasi Pydantic
    │       ├── routes/public_routes.py # Router /, /home, /commands, /console, /crypto, /healthz
    │       ├── routes/api.py         # REST API, OAuth2 Discord & WebSocket /ws
    │       └── static/               # Aset web siap saji (home, commands, crypto, console, 404)
    └── tests/                        # Unit test (core, crypto_lab, social/emote, release_hygiene)
```

---

## Panduan Instalasi & Deployment

### 1. Lingkungan Lokal (Windows / macOS / Linux)

Pastikan **Python 3.10–3.12** dan **FFmpeg** sudah terpasang di sistem (`ffmpeg -version`). Runtime **Deno** akan ikut terpasang otomatis melalui `requirements.txt`.

```bash
git clone [https://github.com/anursyarrifuddin-mage/athena-discord-bot.git](https://github.com/anursyarrifuddin-mage/athena-discord-bot.git)
cd athena-discord-bot

python3 -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1

pip install -r athenaa/requirements.txt
cp athenaa/.env.example athenaa/.env
```

Isi `DISCORD_TOKEN`, `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, dan kunci acak (`python3 -c "import secrets; print(secrets.token_hex(32))"`) di `athenaa/.env`. Jika IP server terkena pembatasan YouTube, tambahkan juga `YTDLP_COOKIES_FILE=/path/ke/cookies.txt` (opsional).

Jalankan bot + web console:

```bash
cd athenaa
python3 -m app.main
```

### 2. Server VPS Linux (Ubuntu / Debian)

```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip ffmpeg libopus0
git clone [https://github.com/anursyarrifuddin-mage/athena-discord-bot.git](https://github.com/anursyarrifuddin-mage/athena-discord-bot.git) /opt/athenaa
cd /opt/athenaa

python3 -m venv .venv
source .venv/bin/activate
pip install -r athenaa/requirements.txt
cp athenaa/.env.example athenaa/.env
nano athenaa/.env
```

Jalankan menggunakan `systemd` (**1 worker saja** agar Gateway Discord tidak ganda):

```ini
[Unit]
Description=Athenaa Discord Bot & Web Console v1.6
After=network.target

[Service]
WorkingDirectory=/opt/athenaa/athenaa
Environment="PATH=/opt/athenaa/.venv/bin:/usr/local/bin:/usr/bin:/bin"
ExecStart=/opt/athenaa/.venv/bin/python -m app.main
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

### 3. Panel Pterodactyl (`/home/container`)

1. Unggah kode terbaru ke `/home/container` (pastikan tidak menimpa file `athenaa/.env` dan database `athenaa/data/athenaa.db` yang sudah ada).
2. Pastikan Startup Command menjalankan `sh start.sh` (port default `0.0.0.0:10031` atau mengikuti `SERVER_PORT`).
3. Script `athenaa/start.sh` otomatis memeriksa Python, `davey`, `yt-dlp[default]`, `deno`, dan `ffmpeg` sebelum menyalakan aplikasi.
4. Setelah bot online dan ada perubahan struktur slash command, jalankan `!sync` di channel Discord (khusus Admin/Owner) agar seluruh **61 slot global** tersinkronisasi.

### 4. Pengembangan Frontend (Opsional)

Jika ingin mengubah tampilan Web Console atau Crypto Lab di folder `src/`:

```bash
npm install
npm run dev          # Mode pengembangan lokal
npm run build        # Build aset produksi
```

---

## Pengujian (Testing)

```bash
cd athenaa
pytest -v
```

Atau jalankan spesifik untuk modul Crypto Lab:

```bash
cd athenaa
pytest tests/test_crypto_lab.py -v
```

---

## Catatan Keamanan

* **Jangan pernah** mengunggah file `.env`, `cookies.txt`, database SQLite (`*.db`), folder cache (`athenaa/data/audio_cache/`), log (`server.log`), atau kunci TLS (`*.key`, `*.pem`) ke repositori publik.
* File `.env.example` dan `athenaa/.env.example` hanya berisi placeholder konfigurasi tanpa kredensial asli.
