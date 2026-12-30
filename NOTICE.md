# NOTICE — Lisensi pihak ketiga

AlphaRoto Studio memakai komponen open-source berikut. Ringkasan ini bukan
nasihat hukum; teks lisensi resmi masing-masing proyek yang berlaku.

- **Robust Video Matting (RVM)** — model AI yang diunduh terpisah dari
  https://github.com/PeterL1n/RobustVideoMatting — berlisensi **GPL-3.0**.
  Model tidak dibundel dalam source ini. Bila mendistribusikan aplikasi
  beserta model RVM, patuhi ketentuan GPL-3.0 (termasuk kewajiban
  menyediakan source code terkait).
- **PySide6 / Qt** — LGPL-3.0 (dengan opsi lisensi komersial dari Qt).
- **OpenCV** — Apache-2.0.
- **NumPy** — BSD-3-Clause.
- **ONNX Runtime** — MIT.
- **imageio-ffmpeg** — BSD-2-Clause; binary FFmpeg yang dibundelnya
  berlisensi LGPL/GPL tergantung build-nya (lihat dokumentasi FFmpeg).
- **FFmpeg** — LGPL-2.1+ / GPL tergantung konfigurasi build; codec VP9
  (libvpx, BSD-3-Clause) dan ProRes dipakai lewat FFmpeg.

Kode AlphaRoto Studio sendiri dibuka publik di GitHub, tetapi belum diberi
lisensi terbuka oleh Ahmad. Keterbukaan repo tidak otomatis memberi izin
menyalin, mengubah, atau mendistribusikan ulang kode AlphaRoto Studio di
luar hak yang diberikan hukum yang berlaku, kecuali Ahmad menambahkan
lisensi nanti. Kewajiban lisensi pihak ketiga di atas tetap berlaku.
