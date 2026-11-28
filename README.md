&lt;div align=&quot;center&quot;&gt;

# Athenaa

**All-in-One Discord Bot & Real-Time Web Console**

[](https://bot.athenaa.my.id/home)
[](https://www.python.org/)
[](https://discordpy.readthedocs.io/)
[](https://fastapi.tiangolo.com/)
[](https://www.sqlite.org/)

[Beranda](https://bot.athenaa.my.id/home) •
[Katalog Perintah](https://bot.athenaa.my.id/commands) •
[Web Console](https://bot.athenaa.my.id/console) •
[Undang Bot](https://bot.athenaa.my.id/invite)

&lt;/div&gt;

---

## Ringkasan

**Athenaa** adalah bot Discord multifungsi yang terintegrasi secara real-time dengan **Web Console** melalui WebSocket. Dirancang ringan dan hemat memori untuk dijalankan di **Pterodactyl** maupun **VPS**, Athenaa menggabungkan pemutar musik berlatensi rendah, katalog 93 subcommand All-in-One, interaksi sosial berbasis GIF, minigames PvP, manajemen tugas akademik, asisten AI percakapan, serta sistem leveling komunitas dalam satu layanan terpadu.

---

## Fitur Utama

### 1. Musik, Voice Engine & Studio Audio
- **Fast Chunked Local Audio Engine**: Mengunduh audio secara penuh per permintaan (*on-demand*) dengan antrean ganda multi-server agar pemutaran tetap stabil tanpa patah-patah.
- **Efek DSP Real-Time**: Mendukung preset *Normal*, *Bassboost*, *Nightcore*, *Vaporwave*, *8D Surround*, *Lo-Fi*, *Karaoke*, dan *Treble* langsung pada stream audio.
- **Kontrol Modern & Auto-Cleanup**: Embed *Now Playing* dengan progress bar langsung yang otomatis terhapus setelah lagu selesai, dilewati, atau dihentikan.
- **Lirik Tersinkronisasi**: Menampilkan lirik otomatis dari LRCLIB lengkap dengan sorotan baris berjalan di Web Console.
- **Manajemen Sesi & Hiburan Voice**: Dilengkapi *Host Lock System*, *AI Smart Autoplay*, *Mode 24/7*, *Smart Auto-Leave*, *Server Music Wrapped*, dan *Voice Quiz* (`/tebaklagu`).

### 2. Web Console & Portal Publik Real-Time
- **Beranda Publik (`/home`)**: Halaman informasi resmi dengan status bot langsung dan metrik server.
- **Katalog Perintah Interaktif (`/commands`)**: Direktori pencarian seluruh perintah lengkap dengan filter kategori, fitur favorit, salin cepat, dan *Command Builder*.
- **Web Console (`/console`)**: Panel kontrol musik real-time dengan login Discord OAuth2, *drag-and-drop* urutan antrean, pengatur volume/DSP, lirik otomatis, dan pemantauan server.

### 3. All-in-One Command Suite (6 Grup • 93 Subcommand)
- **Utility (`/util` — 18 Subcommand)**: Profil member & server, avatar/banner HD, generator warna & QR, konversi unit, cuaca, timestamp Discord, dan *unshorten* URL aman.
- **Developer (`/dev` — 16 Subcommand)**: Encoder/decoder Base64, Hex, Binary, Morse, URL, pemformat JSON, penguji Regex, kalkulator, generator UUID/hash/password, dan kode status HTTP.
- **Fun (`/fun` — 16 Subcommand)**: Polling interaktif, Kerang Ajaib, dadu, *coinflip*, *ship*, *rate*, *Truth or Dare*, *Would You Rather*, fakta acak, kutipan, dan lelucon.
- **Games (`/games` — 10 Subcommand)**: Minigames PvP & multiplayer antar-member (*Rock Paper Scissors*, *Tic-Tac-Toe*, *Blackjack*, *Hangman*, *Trivia*, *Guess*, *Scramble*, *Math*, *Typing Race*, dan *Memory Race*) dengan hadiah EXP.
- **Social (`/social` — 25 Subcommand)**: 23 aksi reaksi GIF anime (`kiss`, `slap`, `hug`, `cuddle`, `bonk`, `punch`, `kick`, `yeet`, `bite`, `kabedon`, dll.), generator **Pet-Pet GIF tangan asli** memakai avatar target (`/social pat`), tombol **Balas!** interaktif khusus target user, kartu profil gabungan, serta sistem reputasi harian.
- **Info (`/info` — 8 Subcommand)**: Pencarian langsung Wikipedia, kamus bahasa Inggris, terjemahan multi-bahasa, info repositori GitHub, paket npm & PyPI, info anime (MAL/Jikan), dan harga kripto live.

### 4. Akademik, Asisten AI & Komunitas
- **Pelacak Tugas & Waskita/Moodle Sync**: Mendukung penambahan tugas manual beserta lampiran file modul, sinkronisasi otomatis kalender `.ics` setiap 1 jam, pengingat harian pukul 00:01 WIB, serta notifikasi bertahap (H-3 hari, H-6 jam, H-1 jam).
- **Asisten Natural & Pengingat**: Mention `@Athena` untuk percakapan santai, kontrol musik berbahasa natural, atau membuat pengingat cepat dengan bahasa sehari-hari (`@Athena ingetin ...`).
- **Utilitas Mahasiswa**: Timer fokus *Pomodoro*, kalkulator simulasi IP/IPK, kalkulator target IPK, kartu belajar kilat (*Flashcard*), dan pengacak kelompok otomatis.
- **Leveling, Leaderboard & AFK**: Sistem perolehan EXP dari aktivitas chat, voice (join, berbicara, mendengarkan, streaming), dan minigames lengkap dengan Top 15 Leaderboard serta status AFK otomatis.

### 5. Keamanan & Optimasi Resource
- **Isolasi Per-Server**: Antrean musik, pengaturan, tugas, dan data leveling dipisahkan secara ketat per server Discord.
- **Perlindungan Keamanan**: Dilengkapi *Host Lock*, proteksi SSRF pada permintaan eksternal, validasi tipe & ukuran lampiran modul, serta enkripsi cadangan database.
- **RAM Optimizer**: Pembersihan cache audio, pembatasan riwayat memori, dan pemantauan RAM/latensi real-time lewat `/stats` dan `/ram_clean`.

---

## Ringkasan Kategori Perintah

| Kategori | Cakupan Utama | Jumlah |
| :--- | :--- | :---: |
| **Musik & Voice** | Pemutaran, antrean, DSP filter, lirik, *Wrapped*, *Voice Quiz* | 27 Command |
| **All-in-One Suite** | `/util`, `/dev`, `/fun`, `/games`, `/social`, `/info` | 6 Grup (93 Subcommand) |
| **Akademik & AI** | Tugas, Waskita sync, pengingat natural, Pomodoro, IPK, Flashcard | 15 Command |
| **Komunitas & Sistem** | Level, Leaderboard, AFK, bantuan, statistik, optimasi RAM | 12 Command |

Daftar lengkap seluruh perintah beserta argumennya dapat diakses langsung melalui [Katalog Perintah Athenaa](https://bot.athenaa.my.id/commands) atau melalui perintah `/help` di Discord.

---

## Portal Web Resmi

| Halaman | Tautan | Fungsi |
| :--- | :--- | :--- |
| **Beranda** | [bot.athenaa.my.id/home](https://bot.athenaa.my.id/home) | Informasi bot, fitur unggulan, dan status layanan |
| **Katalog Perintah** | [bot.athenaa.my.id/commands](https://bot.athenaa.my.id/commands) | Pencarian perintah, filter kategori, dan *Command Builder* |
| **Web Console** | [bot.athenaa.my.id/console](https://bot.athenaa.my.id/console) | Kontrol pemutar musik, antrean, dan pengaturan server |
| **Undang Bot** | [bot.athenaa.my.id/invite](https://bot.athenaa.my.id/invite) | Tautan resmi untuk menambahkan Athenaa ke server Discord |

---

## Teknologi yang Digunakan

| Komponen | Teknologi |
| :--- | :--- |
| **Bot Framework** | Python 3.12+, `discord.py` 2.x (Slash Commands & UI Components), Voice DAVE E2EE |
| **Web & Real-Time** | FastAPI, Uvicorn, WebSocket, Discord OAuth2 |
| **Audio & Media** | `yt-dlp`, FFmpeg (Opus), Pillow, `pet-pet-gif` |
| **Penyimpanan Data** | SQLite (WAL Mode) dengan backup terkompresi & terenkripsi |
| **Integrasi Publik** | LRCLIB, NEKOSBEST, Jikan API, Wikipedia API, GitHub/npm/PyPI API |

---

## Prasyarat Sistem

Sebelum melakukan instalasi di lokal maupun server, pastikan hal berikut sudah tersedia:
- **Python 3.12** atau versi lebih baru.
- **FFmpeg** dan pustaka **libopus** terpasang dan terdaftar di `PATH`.
- Aplikasi bot di **Discord Developer Portal** dengan **Message Content Intent**, **Server Members Intent**, dan **Voice States** diaktifkan.
- Redirect URI OAuth2 pada Discord Developer Portal diarahkan ke `https://<domain-anda>/auth/discord/callback` (atau `http://localhost:10031/auth/discord/callback` untuk lokal).

---

## Panduan Instalasi

### A. Instalasi di Lokal (Windows / macOS / Linux)

1. **Unduh atau Clone Repositori**
   Masuk ke folder proyek `athenaa` setelah mengunduh atau melakukan clone repositori.

2. **Buat dan Aktifkan Virtual Environment**
   - **Windows (PowerShell):**
     ```powershell
     python -m venv .venv
     .venv\Scripts\Activate.ps1
     ```
   - **macOS / Linux:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

3. **Pasang Dependensi Python**
   ```bash
   pip install -r requirements.txt
   ```

4. **Konfigurasi Variabel Lingkungan (`.env`)**
   Salin berkas `.env.example` menjadi `.env`, lalu isi minimal variabel utama berikut:
   - `DISCORD_BOT_TOKEN`, `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`
   - `WEB_BASE_URL` (contoh lokal: `http://localhost:10031`) dan `WEB_PORT` (default `10031`)
   - `OWNER_DISCORD_ID` dan `MAIN_GUILD_ID`
   - *Opsional*: `GEMINI_API_KEY` (untuk AI chat & Autoplay) serta kredensial/URL iCal Waskita.

5. **Jalankan Aplikasi**
   ```bash
   python -m app.main
   ```
   Setelah aktif, bot Discord langsung online dan Web Console dapat dibuka di `http://localhost:10031/home`.

---

### B. Instalasi di Server VPS (Ubuntu / Debian)

1. **Pasang Paket Sistem**
   ```bash
   sudo apt update && sudo apt install -y python3 python3-venv python3-pip ffmpeg libopus0 git
   ```

2. **Siapkan Proyek & Virtual Environment**
   Masuk ke direktori proyek `athenaa`, buat virtual environment, lalu pasang seluruh dependensi:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install --upgrade pip && pip install -r requirements.txt
   ```

3. **Konfigurasi `.env`**
   Salin `.env.example` menjadi `.env`, sesuaikan `WEB_BASE_URL` dengan domain publik Anda (misalnya `https://bot.athenaa.my.id`), dan pastikan `WEB_HOST=0.0.0.0`.

4. **Jalankan Layanan di Background**
   Beri izin eksekusi pada skrip startup lalu jalankan:
   ```bash
   chmod +x start.sh
   ./start.sh
   ```
   Untuk penggunaan produksi 24/7, disarankan menjalankan `start.sh` menggunakan layanan **`systemd`** atau sesi **`tmux`/`screen`**, serta memasang *reverse proxy* (**Nginx** / **Caddy** / **Cloudflare Tunnel**) menuju port `10031` agar mendukung HTTPS dan WebSocket (`wss://`).

---

### C. Instalasi di Panel Pterodactyl

1. **Unggah Berkas Rilis**: Buka tab **Files** di panel Pterodactyl (`/home/container`), unggah arsip rilis proyek, lalu klik **Unarchive**.
2. **Atur Konfigurasi `.env`**: Pastikan berkas `.env` berada di `/home/container/athenaa/.env` dengan `WEB_PORT` sesuai port alokasi kontainer (atau biarkan otomatis mengikuti `SERVER_PORT`).
3. **Konfigurasi Startup**: Pastikan egg Python 3.12 memiliki `requirements.txt` terpasang dan *Startup Command* menjalankan `bash athenaa/start.sh` (atau `python3 -m app.main` dari dalam folder `athenaa`).
4. **Jalankan Server**: Klik **Start** atau **Restart** pada panel. Pastikan hanya menjalankan **1 instance/worker** agar koneksi Discord Gateway tidak ganda.
5. **Sinkronisasi Perintah**: Slash command disinkronkan otomatis saat startup. Jika Discord masih menampilkan daftar perintah lama, administrator dapat mengetik `!sync` di channel teks server.

---

## Catatan Pembaruan & Keamanan Data

- Berkas `.env`, database aktif (`athenaa.db`), dan folder `backups/` dipisahkan dari paket rilis agar proses pembaruan berkas tidak menimpa konfigurasi maupun data server yang sudah ada.
- Gunakan perintah `/stats` untuk memantau penggunaan RAM/latensi secara berkala dan `/ram_clean` untuk membersihkan cache memori kapan saja.

---

## Kredit & Lisensi

Athenaa memanfaatkan berbagai proyek sumber terbuka dan API publik, termasuk `discord.py`, `FastAPI`, `yt-dlp`, `FFmpeg`, `LRCLIB`, `NEKOSBEST`, dan `pet-pet-gif`. Seluruh aset GIF dan lirik tunduk pada ketentuan masing-masing penyedia layanan.
