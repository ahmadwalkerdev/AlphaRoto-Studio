# AlphaRoto Studio

Aplikasi desktop lokal (Python + PySide6) untuk **auto-rotoscoping** dan
**penghapusan background** video dengan output yang benar-benar memiliki
**alpha channel asli** — bukan MP4 biasa.

Target: Windows 10/11 64-bit, NVIDIA CUDA (dioptimalkan untuk RTX 3070 Ti /
VRAM 8 GB) dengan fallback otomatis ke CPU. FFmpeg dibundel lewat
`imageio-ffmpeg`, jadi tidak perlu setup FFmpeg manual.

Repo resmi: <https://github.com/ahmadwalkerdev/AlphaRoto-Studio>

Unduh installer Windows terbaru dari
[GitHub Releases](https://github.com/ahmadwalkerdev/AlphaRoto-Studio/releases/latest),
lalu jalankan `AlphaRotoStudio-Setup-<versi>.exe`. File `update.json` di
rilis yang sama dipakai updater bawaan aplikasi dan tidak perlu diunduh
manual.

## Fitur

- **Input & batch**: drag-and-drop atau pilih video `.mp4/.mov/.webm/.mkv`,
  tambah folder (rekursif opsional), antrean dengan resolusi/FPS/durasi dan
  estimasi waktu (perkiraan kasar; ETA nyata saat proses berjalan).
- **Mode Chroma Key + Despill** (background solid hijau/magenta/dll):
  eyedropper klik pada preview, input hex, color picker, similarity/tolerance,
  smoothness, despill, erode/dilate tepi, feather.
- **Mode AI Auto Rotoscope (Matting)**: Robust Video Matting (RVM) ONNX dengan
  recurrent states antar-frame (konsisten, tidak berkedip), FP16 di CUDA,
  FP32 direkomendasikan di CPU, downsample ratio otomatis per resolusi.
- **Mode Hybrid Matte + Key**: alpha AI distabilkan temporal (anti-flicker
  adaptif), lalu key hanya membersihkan area yang yakin background/halo.
  Foreground yang yakin menurut AI (alpha > 0,9) dipertahankan utuh sehingga
  elemen UI/teks tajam tidak digerogoti; despill tetap diterapkan.
- **Masking Detail Kabel/Panel** (opsional, mode Hybrid): dua jalur alpha
  digabungkan dengan masking. Hybrid menjadi base yang menjaga tubuh, kaus
  putih, dan rambut; jalur Chroma detail yang lebih agresif hanya boleh
  *menambah* alpha pada kabel/panel berwarna atau gelap yang lolos mask
  saturasi/value/jarak warna dari key. Ada level **Seimbang (E)** dan
  **Kuat (F)**, plus tombol **Preset Avatar Putih + Kabel** sekali klik.
- **Preview & inspeksi tepi**: Original / Alpha Mask / Checkerboard /
  Despill Overlay (area spill ditandai merah), split-view dengan slider,
  zoom roda mouse, pan drag, klik ganda reset, slider frame.
- **Export alpha asli** lewat pipe raw RGBA ke FFmpeg:
  - WebM VP9 `yuva420p` (CRF dan/atau target bitrate; audio Opus).
  - MOV ProRes 4444 `yuva444p10le` (mastering/compositing; audio PCM).
  - PNG sequence RGBA (+ `*_audio.wav` bila audio dipertahankan).
  - Audio asli dipertahankan atau mute; bila tidak ada stream audio, log
    memberi tahu dan proses lanjut tanpa audio.
  - Output tidak menimpa diam-diam: nama unik `*_alpha`, `*_alpha_2`, dst.
    File parsial saat cancel dibersihkan.
  - Resolusi ganjil untuk WebM `yuva420p` di-pad transparan 1 piksel di
    kanan/bawah (tanpa distorsi, tanpa crop isi).
- **UX**: progress per-frame dan per-file, log ber-timestamp bisa di-copy/
  disimpan, cancel aman, preset auto-save JSON dan dimuat saat startup,
  tombol reset preset. Tema gelap bersih minimalis, UI Bahasa Indonesia.
- **Installer + update dalam aplikasi**: installer Windows NSIS per-user
  tanpa admin (`AlphaRotoStudio-Setup-<versi>.exe`) memasang payload
  PyInstaller **onedir** berisi aplikasi utama + Alpha MOV Player yang
  berbagi folder `_internal`, shortcut Start Menu (Desktop opsional), dan
  uninstaller. Sekali instal langsung terpasang di
  `%LOCALAPPDATA%\Programs\AlphaRoto Studio`, bukan portable. Update
  permanen memakai GitHub Releases repo resmi sebagai jalur utama: tombol
  **Cek Update** dan cek otomatis langsung membaca manifest bawaan
  `https://github.com/ahmadwalkerdev/AlphaRoto-Studio/releases/latest/download/update.json`
  tanpa perlu mengisi URL. Pengguna tetap bisa mengganti URL manifest,
  atau memakai kode update sementara `ALPHAROTO-UPDATE-v1:...` sekali
  pakai dari Direktur/Sky / JSON manifest mentah sebagai cadangan.
  Aplikasi mengunduh installer versi baru lewat
  HTTPS, memverifikasi ukuran + SHA-256 wajib, lalu menginstal senyap
  (`/S /RESTARTAPP=1`) dan membuka aplikasi lagi otomatis. Preset, model
  AI, dan konfigurasi di `%LOCALAPPDATA%\AlphaRotoStudio` tidak disentuh
  update.
- **Alpha MOV Player** (tombol di jendela utama atau `AlphaMovPlayer.exe`
  mandiri): putar MOV ProRes 4444 / WebM VP9 alpha dengan frame RGBA asli
  dari FFmpeg, bukan tampilan hitam pemutar bawaan. Preset background:
  Checker Terang/Gelap (ukuran kotak bisa diatur), Hitam, Putih, Hijau
  Chroma, Magenta, Biru, Merah, Abu Studio, Gradasi Studio, Warna Custom,
  dan Gambar Custom. Ada mode Composite / Alpha Mask / RGB Mentah / Split,
  play-pause, seek, step frame, loop, speed, volume audio, zoom/pan,
  fullscreen, snapshot PNG, drag-and-drop, serta verdict otomatis
  "Background hilang bersih / Sebagian transparan / belum hilang / tidak
  ada alpha" dari statistik alpha frame nyata (persen transparan,
  semi-transparan, opaque, alpha sudut).

## Batas penting (jujur)

- **RVM adalah human matting**: terbaik untuk orang/manusia. Objek umum,
  hewan, kendaraan, dan elemen UI **tidak dijamin** terdeteksi AI. Untuk
  background solid/UI, gunakan mode Chroma atau Hybrid.
- Kualitas tepi bergantung kualitas video sumber (kompresi, motion blur,
  pencahayaan, warna pakaian yang mirip background).
- Model AI **tidak dibundel** di source/exe; unduh eksplisit dari aplikasi.

## Masking detail dua jalur dan Preset Avatar Putih + Kabel

Untuk avatar/orang di depan background putih yang memakai kaus putih tetapi
juga punya kabel tipis atau panel berwarna, klik **Preset Avatar Putih +
Kabel** di panel kanan. Preset sekali klik ini mengisi:

- Mode **Hybrid**, warna key `#ffffff`, similarity 0,07, smoothness 0,10,
  despill 0,15, feather 0,7 px, erode/dilate 0, anti-flicker 0,45,
  downsample AI otomatis, export **MOV ProRes 4444**.
- **Masking Detail Kabel/Panel** aktif level **Seimbang (E)**, kekuatan
  0,92, similarity detail 0,12, smoothness detail 0,08.
- Model AI, provider, folder output, audio, dan CRF/bitrate pilihanmu
  tidak dihapus preset.

Cara kerjanya: alpha Hybrid diselesaikan dulu sebagai base. Jalur Chroma
detail dihitung terpisah (erode -1, feather 0,5 px), lalu digerbangi mask
berbasis selisih saturasi/value HSV terhadap warna key dan jarak warna RGB
ternormalisasi dari key. Hasil akhir adalah
`max(alpha Hybrid, alpha Chroma detail × mask × kekuatan)`, dan rescue
hanya aktif bila alpha Chroma detail > 0,35. Karena hanya mengambil nilai
maksimum, jalur Chroma tidak bisa membolongi kaus putih atau foreground
lain yang sudah dipertahankan Hybrid.

Dua level mask tersedia:

- **Seimbang (E)** — bawaan preset. Untuk key putih: saturasi
  smoothstep 0,14→0,30 ATAU value turun 0,88→0,72, dikali jarak key
  0,14→0,28, kekuatan bawaan 0,92. Ini pilihan aman untuk panel
  semi-transparan.
- **Kuat (F)** — untuk kabel/panel yang masih kurang utuh. Untuk key
  putih: saturasi 0,08→0,22 ATAU value turun 0,94→0,80, dikali jarak key
  0,09→0,22, kekuatan bawaan 1,00. Mask membuka lebih awal, jadi panel
  semi-transparan bisa menjadi lebih opaque dan detail pucat lebih mudah
  ikut terangkat.

Slider **Kekuatan Masking Detail**, **Similarity Detail**, dan
**Smoothness Detail** tetap bisa diatur manual sesudah memilih level.
Untuk warna key selain putih, gate memakai selisih absolut saturasi/value
terhadap key dan jarak warna dari key; hasilnya tetap perlu dicek di
preview karena detail yang warnanya sangat dekat dengan key memang tidak
bisa dibedakan secara andal hanya dari warna.

## Menjalankan dari source (Windows)

```bat
run_dev.bat
```

atau manual:

```bat
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python run.py
```

Untuk NVIDIA CUDA, gunakan venv terpisah dengan `requirements-gpu.txt`
(jangan mencampur `onnxruntime` dan `onnxruntime-gpu` di venv yang sama):

```bat
py -3 -m venv .venv-gpu
.venv-gpu\Scripts\python -m pip install -r requirements-gpu.txt
.venv-gpu\Scripts\python run.py
```

Python 3.10–3.12 64-bit direkomendasikan.

## Mengunduh model AI (RVM)

Di panel **Model AI**, klik **Unduh FP16 (CUDA)** atau **Unduh FP32 (CPU)**.
Aplikasi mengunduh dari rilis resmi Robust Video Matting:

- FP16: `https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp16.onnx`
  (MD5 terverifikasi: `f8c8ae3ed12f3d6ba09211b58a406a28` — aplikasi memeriksa
  MD5 ini dan membuang file bila tidak cocok.)
- FP32: `https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx`

Model disimpan di `%LOCALAPPDATA%\AlphaRotoStudio\models\` (atau folder
`models\` di samping aplikasi bila ada dan bisa ditulis). Kamu juga bisa
memilih file `.onnx` manual lewat tombol **Pilih File .onnx Manual**.
Kegagalan unduh ditampilkan apa adanya di log dan dialog — tidak disembunyikan.
CLI juga bisa: `python -m alpha_roto.cli --download-model fp16`.

## Build payload onedir + installer NSIS (sekali di PC Windows)

```bat
build_windows.bat
```

Pilih **2** untuk NVIDIA CUDA (RTX) atau **1** untuk CPU. Script membuat
venv, menginstal dependensi + PyInstaller, lalu membekukan aplikasi menjadi
satu payload **onedir** windowed:

```
dist\AlphaRotoStudio\
├── AlphaRotoStudio.exe
├── AlphaMovPlayer.exe
└── _internal\          (Python, PySide6/Qt, OpenCV, ONNX Runtime, FFmpeg,
                          DLL native; dipakai bersama kedua exe)
```

Sesudah itu script otomatis memanggil `build_installer.bat`, yang membungkus
payload tersebut dengan **NSIS** menjadi
`dist-installer\AlphaRotoStudio-Setup-<versi>.exe` beserta
`dist-installer\update.json`. Bila NSIS belum terpasang, script menawarkan
memasangnya lewat winget (`NSIS.NSIS`); menolaknya hanya melewati installer,
payload onedir di `dist\AlphaRotoStudio\` tetap jadi. Spec mengumpulkan
binary FFmpeg dari `imageio-ffmpeg` dan DLL ONNX Runtime (termasuk provider
CUDA pada varian GPU). UPX sengaja dimatikan karena bisa merusak DLL
CUDA/ONNX. `AlphaMovPlayer.spec` hanya jalur opsional player-saja onedir;
rilis utama memakai payload gabungan dari `AlphaRotoStudio.spec`.

Batas jujur: tahap freeze Python/PySide6/DLL native tetap wajib di Windows
atau CI Windows, karena binary-nya harus cocok dengan PC pengguna. Script
NSIS sendiri bisa dikompilasi ulang di Linux dengan `makensis` sesudah
payload Windows tersedia, tetapi itu tidak menggantikan freeze Windows.

Catatan: payload/installer hasil build **tidak** berisi model AI; pengguna
mengunduhnya sekali dari dalam aplikasi. Varian GPU membundel allowlist
DLL runtime CUDA 12/cuDNN 9 yang benar-benar dibutuhkan provider CUDA
dan model RVM dari paket NVIDIA resmi (bukan semua DLL paket NVIDIA),
jadi CUDA Toolkit/cuDNN sistem tidak wajib; driver NVIDIA yang cukup
baru tetap wajib (CUDA 12.8:
driver Windows 570.65+). Provider tersedia di log bukan bukti CUDA aktif;
cek baris "Provider aktif sesi" harus memuat `CUDAExecutionProvider`.
Installer belum code-signed, jadi SmartScreen bisa memperingatkan publisher
tidak dikenal; periksa SHA-256 dari `update.json`/rilis sebelum memilih
**More info → Run anyway**.

## Installer dan update dalam aplikasi

Instal pertama cukup jalankan `AlphaRotoStudio-Setup-<versi>.exe` sekali:
langsung terpasang, bukan portable dan tidak perlu ekstrak manual.
Installer NSIS bersifat per-user (tanpa admin) ke
`%LOCALAPPDATA%\Programs\AlphaRoto Studio`, membuat shortcut Start Menu
(Desktop opsional, bisa dimatikan di halaman komponen), opsi menjalankan
aplikasi sesudah instal, dan uninstaller. Upgrade menimpa folder program;
downgrade senyap ditolak. Model AI, preset, dan konfigurasi update berada
terpisah di `%LOCALAPPDATA%\AlphaRotoStudio`, jadi tidak hilang saat update
atau uninstall.

Jalur utama update adalah **GitHub Releases permanen** di repo resmi
<https://github.com/ahmadwalkerdev/AlphaRoto-Studio>. Aplikasi membawa URL
manifest bawaan
`https://github.com/ahmadwalkerdev/AlphaRoto-Studio/releases/latest/download/update.json`,
jadi tombol **Cek Update** dan cek otomatis saat aplikasi dibuka langsung
bekerja tanpa mengisi URL apa pun.

Tombol **Cek Update** tetap menerima tiga bentuk masukan bila pengguna
ingin mengganti jalur bawaan:

- **URL manifest HTTPS `update.json`** lain. URL pengganti ini disimpan
  dan dicek otomatis saat aplikasi dibuka.
- **Kode update sementara** `ALPHAROTO-UPDATE-v1:...` dari Direktur/Sky
  untuk link unggahan yang kedaluwarsa. Kode sekali pakai, tidak disimpan,
  dan tidak memicu cek otomatis berulang.
- **JSON manifest mentah** yang ditempel langsung, juga sekali pakai dan
  tidak disimpan.

Ketiganya melewati validasi yang sama: `installer_url` wajib HTTPS (HTTP
hanya localhost untuk pengujian), SHA-256 wajib 64 hex, ukuran positif bila
ada, `installer_type` harus `nsis` bila ada, dan kode yang sudah melewati
`expires_at` ditolak. Bila versi manifest lebih baru, aplikasi menawarkan
**Download & Install** (tidak pernah instal diam-diam tanpa persetujuan,
dan diblokir saat batch sedang berjalan). Installer NSIS hanya dijalankan
senyap bila ukuran dan SHA-256 cocok persis dengan manifest, lalu aplikasi
dibuka lagi otomatis.

### Alur rilis sementara seperti Sky (cadangan)

1. Build Setup di Windows dengan `build_windows.bat` (pilih 2 untuk CUDA),
   menghasilkan `dist-installer\AlphaRotoStudio-Setup-<versi>.exe` dan
   `dist-installer\update.json`. Installer tetap harus dibangun di
   Windows/CI Windows; kode update tidak mengubah source ZIP menjadi
   installer.
2. Kirim file Setup hasil build itu ke Direktur.
3. Direktur mengunggah Setup ke penyimpanan sementara Muse, lalu membuat
   kode update dari file/URL unggahan itu, misalnya:

   ```bat
   python tools\make_update_code.py ^
     --installer dist-installer\AlphaRotoStudio-Setup-1.3.2.exe ^
     --installer-url https://URL-UNGGAHAN-SEMENTARA/AlphaRotoStudio-Setup-1.3.2.exe ^
     --version 1.3.2 --valid-days 2 --notes "Catatan rilis"
   ```

   Script menghitung ukuran + SHA-256 dan mencetak kode
   `ALPHAROTO-UPDATE-v1:...`; script tidak mengunggah file apa pun. Kode
   juga bisa dibuat dari `update.json` yang sudah ada dengan
   `--manifest dist-installer\update.json` plus `--installer-url`.
4. Direktur mengirim kode update beserta tanggal kedaluwarsanya ke Ahmad.
5. Ahmad klik **Cek Update** → **Tempel Kode/URL Lain** (bila sudah ada URL
   tersimpan) → tempel kode → **Download & Install**. Aplikasi mengunduh
   installer, memverifikasi ukuran + SHA-256, menginstal senyap menimpa
   versi lama, lalu membuka lagi otomatis. Preset, model AI, dan
   konfigurasi AppData tetap aman.

Peringatan: siapa pun yang memegang link/kode update bisa mengunduh
installer selama belum kedaluwarsa, jadi jangan disebar publik. Sesudah
kedaluwarsa, minta kode baru ke Direktur/Sky.

### Rilis permanen GitHub (jalur utama)

Workflow `.github/workflows/release-windows.yml` membangun rilis Windows
di GitHub Actions (`windows-latest`): install dependensi GPU + PyInstaller
+ pytest, jalankan unit test, verifikasi tag cocok dengan
`alpha_roto.__version__`, build payload PyInstaller onedir, pasang NSIS,
buat installer + `update.json`, tampilkan ukuran dan SHA-256, lalu
buat/perbarui GitHub Release berisi
`AlphaRotoStudio-Setup-<versi>.exe` dan `update.json`.

Dua cara memicu rilis:

- **Tag:** naikkan `alpha_roto.__version__` dan versi installer NSIS ke
  versi baru, commit ke `main`, lalu buat dan push tag yang cocok,
  misalnya `v1.3.2`. Workflow gagal bila tag dan
  `alpha_roto.__version__` tidak sama.
- **Manual dari GitHub Actions:** jalankan workflow **Release Windows**
  lewat **Run workflow** dari branch `main`, isi input `tag` (bawaan
  `v1.3.2`). Untuk rilis pertama, workflow membuat tag dan GitHub Release
  dari commit `main` yang sedang dijalankan, jadi tag manual tidak wajib.
  Input tag tetap harus cocok dengan `alpha_roto.__version__`.

Menjalankan ulang workflow untuk tag dan commit yang sama bersifat
idempotent: aset rilis diunggah ulang dengan `--clobber`. Tag yang sudah
menunjuk commit lain ditolak agar aset tidak diganti dari source berbeda;
gunakan versi/tag baru untuk source baru.

Sesudah rilis terbit, aplikasi yang sudah terpasang membaca manifest
stabil
`https://github.com/ahmadwalkerdev/AlphaRoto-Studio/releases/latest/download/update.json`
secara otomatis. Kode update sementara tetap bisa ditempel kapan pun
lewat **Tempel Kode/URL Lain** sebagai cadangan tanpa menghapus jalur
GitHub bawaan.

## Alpha MOV Player dari source

```bat
.venv\Scripts\python run_player.py hasil_alpha.mov
:: atau lewat aplikasi utama:
.venv\Scripts\python run.py --player hasil_alpha.mov
```

Seret file `.mov/.webm` ke jendela player, tekan Play, lalu ganti preset
background/checker. Bila checker terlihat menembus area background dan
verdict menyatakan background hilang bersih, alpha bekerja. Alpha Mask
putih = opaque, hitam = transparan. Gambar yang diseret ke player sesudah
video terbuka menjadi background custom.

## CLI headless (pengujian/otomasi)

```bat
.venv\Scripts\python -m alpha_roto.cli input.mp4 --mode chroma --key #00b140 --format webm
.venv\Scripts\python -m alpha_roto.cli input.mp4 --mode hybrid --format mov
.venv\Scripts\python -m alpha_roto.cli input.mp4 --preset-avatar-putih --model model.onnx
.venv\Scripts\python -m alpha_roto.cli input.mp4 --mode hybrid --key #ffffff --detail-rescue --detail-level strong --format mov
.venv\Scripts\python -m alpha_roto.cli input.mp4 --mode ai --format png --no-audio
```

## Pilihan format alpha

| Format | Pixel format | Cocok untuk | Audio |
|---|---|---|---|
| WebM VP9 | `yuva420p` | Web, overlay ringan, file kecil | Opus |
| MOV ProRes 4444 | `yuva444p10le` | Mastering, compositing (Premiere/Resolve/AE) | PCM |
| PNG sequence | RGBA 8-bit | Frame-by-frame, pipeline custom | WAV terpisah |

Catatan: sebagian pemutar (termasuk pemutar bawaan Windows) tidak menampilkan
alpha WebM/ProRes dengan benar; gunakan Alpha MOV Player bawaan proyek ini,
editor video, atau browser untuk memeriksa transparansi.

## Troubleshooting

**Build gagal `PermissionError: [WinError 5] Access is denied` di `dist\AlphaRotoStudio\`**
- Artinya payload onedir hasil build sebelumnya terkunci, biasanya karena
  aplikasi masih berjalan atau antivirus sedang memindai exe/DLL-nya.
  Bukan error kode.
- Tutup AlphaRoto Studio dan Alpha MOV Player, lalu jalankan
  `build_windows.bat` lagi. Script memeriksa proses yang berjalan dan
  menghapus payload lama dengan retry sebelum build dimulai.
- Jangan menghapus folder `.venv-gpu`; dependensi CUDA tidak perlu
  diunduh ulang.

**CUDA tidak terpakai / fallback CPU**
- Pastikan memakai venv `requirements-gpu.txt` (bukan `onnxruntime` CPU).
- Log aplikasi menampilkan provider yang tersedia dan yang aktif; bila CUDA
  gagal, alasannya ditulis di log dan proses lanjut di CPU.
- Rilis GPU dipin ke `onnxruntime-gpu[cuda,cudnn]>=1.21,<1.27` (build
  CUDA 12.8 + cuDNN 9; >=1.27 default CUDA 13) dan spec PyInstaller
  membundel DLL NVIDIA ke `_internal/onnxruntime/capi`. Bila log tetap
  fallback CPU, perbarui driver NVIDIA (Windows 570.65+ untuk CUDA 12.8)
  dan kirim baris provider diminta/aktif dari log.
- Model FP16 di CPU bisa lambat; gunakan FP32 untuk CPU.

**FFmpeg tidak ditemukan**
- Normalnya terbundel via `imageio-ffmpeg`. Bila log menyatakan tidak
  ditemukan, instal ulang dependensi, atau letakkan `ffmpeg.exe` di samping
  aplikasi / tambahkan ke PATH.

**Model hilang / gagal unduh**
- Periksa koneksi internet; error unduhan ditampilkan apa adanya.
- Unduh manual dari URL resmi di atas lalu pilih lewat tombol file `.onnx`.
- MD5 FP16 tidak cocok berarti file rusak/terpotong; unduh ulang.

**Hasil key menggerogoti foreground / halo tersisa**
- Ambil warna key dengan eyedropper dari area background yang representatif.
- Naikkan similarity perlahan; gunakan erode -1 dan despill lebih tinggi
  untuk halo; smoothness/feather untuk tepi kasar.
- Untuk subjek manusia tanpa background solid, coba Hybrid.

**Disk penuh / output error** — pesan error FFmpeg ditampilkan di log;
output parsial dibersihkan otomatis.

## Struktur proyek

```
alpha-roto-studio/
├── .github/workflows/release-windows.yml # build + rilis GitHub Actions
├── run.py                     # titik masuk GUI (--player untuk player)
├── run_player.py              # titik masuk Alpha MOV Player mandiri
├── AlphaRotoStudio.spec       # PyInstaller onedir gabungan (2 exe, 1 _internal)
├── AlphaMovPlayer.spec        # opsional: player-saja onedir
├── build_windows.bat          # build payload CPU/GPU + installer NSIS
├── build_installer.bat        # installer NSIS + update.json
├── installer/AlphaRotoStudio.nsi
├── tools/make_update_manifest.py
├── tools/make_update_code.py  # kode update sementara ALPHAROTO-UPDATE-v1
├── run_dev.bat                # jalan dari source
├── requirements.txt           # CPU
├── requirements-gpu.txt       # NVIDIA CUDA
├── requirements-dev.txt       # pytest + PyInstaller
├── alpha_roto/
│   ├── cli.py                 # CLI headless
│   ├── core/                  # logika murni (tanpa GUI)
│   │   ├── settings.py        # pengaturan + preset JSON
│   │   ├── video.py           # metadata, antrean file, estimasi
│   │   ├── chroma.py          # key, despill, tepi, temporal, hybrid
│   │   ├── rvm.py             # unduh model + runner RVM recurrent
│   │   ├── ffmpeg_tools.py    # temukan FFmpeg, perintah export alpha
│   │   ├── alpha_player.py    # probe alpha, preset bg/checker, verdict
│   │   ├── updater.py         # manifest, unduh + verifikasi installer
│   │   └── pipeline.py        # decode -> matte -> pipe RGBA -> export
│   └── ui/                    # PySide6
│       ├── main_window.py     # jendela utama
│       ├── alpha_player_window.py # Alpha MOV Player
│       ├── preview.py         # zoom/pan/split/eyedropper
│       ├── worker.py          # thread batch + unduhan
│       └── theme.py           # tema gelap minimalis
├── tests/                     # unit test core, masking, packaging, updater
├── models/                    # model .onnx hasil unduhan (tidak di source)
└── assets/
```

## Lisensi

Source AlphaRoto Studio dibuka publik di GitHub untuk dilihat dan diunduh,
tetapi **belum diberi lisensi terbuka** oleh Ahmad. Keterbukaan repo tidak
otomatis memberi izin menyalin, mengubah, atau mendistribusikan ulang kode
AlphaRoto Studio di luar hak yang diberikan hukum yang berlaku, kecuali
Ahmad menambahkan lisensi nanti.

Lihat `NOTICE.md` untuk lisensi pihak ketiga. Robust Video Matting
berlisensi GPL-3.0; bila kamu mendistribusikan aplikasi ini beserta model
RVM, patuhi ketentuan GPL-3.0.
