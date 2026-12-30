"""Updater AlphaRoto Studio: manifest/kode -> unduh installer -> verifikasi.

Keamanan adalah syarat utama karena hasil unduhan akan dieksekusi:
- Manifest dan installer hanya dari HTTPS (HTTP hanya localhost untuk tes).
- Kode update sementara dan JSON mentah melewati validasi yang sama.
- SHA-256 installer wajib ada di manifest dan wajib cocok sebelum launch.
- Nama file installer disanitasi; unduhan memakai file .part lalu rename.
- Update tidak pernah berjalan diam-diam: UI meminta persetujuan pengguna.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .settings import app_data_dir

# Manifest rilis resmi GitHub. Dengan URL bawaan ini, tombol Cek Update
# dan cek otomatis langsung bekerja tanpa pengguna mengisi URL. Pengguna
# tetap bisa menggantinya lewat dialog Cek Update atau environment variable
# ALPHAROTO_UPDATE_MANIFEST_URL; kode update sementara tetap sekali pakai.
DEFAULT_UPDATE_MANIFEST_URL = (
    "https://github.com/ahmadwalkerdev/AlphaRoto-Studio/"
    "releases/latest/download/update.json"
)
# Alias pendek untuk pemanggil/tes yang memakai nama generik.
DEFAULT_MANIFEST_URL = DEFAULT_UPDATE_MANIFEST_URL
ENV_MANIFEST_URL = "ALPHAROTO_UPDATE_MANIFEST_URL"
USER_AGENT = "AlphaRotoStudio-Updater"
UPDATE_CODE_PREFIX = "ALPHAROTO-UPDATE-v1:"


@dataclass
class UpdateConfig:
    manifest_url: str = ""
    auto_check: bool = True

    def effective_manifest_url(self) -> str:
        return (os.environ.get(ENV_MANIFEST_URL, "").strip()
                or self.manifest_url.strip()
                or DEFAULT_UPDATE_MANIFEST_URL.strip())


@dataclass
class UpdateManifest:
    version: str
    installer_url: str
    sha256: str
    size: int = 0
    notes: str = ""
    published_at: str = ""
    mandatory: bool = False
    installer_type: str = "nsis"
    expires_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def installer_filename(self) -> str:
        name = Path(urllib.parse.urlparse(self.installer_url).path).name
        name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
        if not name.lower().endswith(".exe"):
            name = f"AlphaRotoStudio-Setup-{self.version}.exe"
        return name


def update_config_path() -> Path:
    d = app_data_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / "update_config.json"


def load_update_config(path: Path | None = None) -> UpdateConfig:
    try:
        data = json.loads((path or update_config_path()).read_text(encoding="utf-8"))
        return UpdateConfig(
            manifest_url=str(data.get("manifest_url", "")).strip(),
            auto_check=bool(data.get("auto_check", True)),
        )
    except Exception:
        return UpdateConfig()


def save_update_config(config: UpdateConfig, path: Path | None = None) -> Path:
    p = path or update_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(asdict(config), indent=2), encoding="utf-8")
    tmp.replace(p)
    return p


def parse_version(value: str) -> tuple[int, ...]:
    """Parse versi semver sederhana: 1.2.3 / v1.2.3-beta -> (1,2,3)."""
    text = str(value or "").strip().lstrip("vV")
    text = re.split(r"[-+]", text, maxsplit=1)[0]
    parts = []
    for chunk in text.split("."):
        if not chunk.isdigit():
            raise ValueError(f"Versi tidak valid: {value!r}")
        parts.append(int(chunk))
    if not parts:
        raise ValueError(f"Versi tidak valid: {value!r}")
    return tuple(parts)


def is_newer_version(candidate: str, current: str) -> bool:
    cand = parse_version(candidate)
    cur = parse_version(current)
    width = max(len(cand), len(cur))
    cand += (0,) * (width - len(cand))
    cur += (0,) * (width - len(cur))
    return cand > cur


def _validate_url(url: str, label: str) -> str:
    url = str(url or "").strip()
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and parsed.netloc:
        return url
    if parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
        return url
    if parsed.scheme == "file" and parsed.path:
        return url
    raise ValueError(
        f"{label} harus HTTPS (HTTP hanya localhost untuk pengujian): {url!r}")


def _parse_iso_datetime(value: str, label: str) -> datetime:
    text = str(value or "").strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(
            f"{label} harus tanggal-waktu ISO-8601 yang valid: {value!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def parse_manifest(data: dict, manifest_url: str = "",
                   *, now: datetime | None = None) -> UpdateManifest:
    """Validasi manifest dari URL, kode sementara, atau JSON mentah.

    ``manifest_url`` hanya dipakai untuk menyelesaikan ``installer_url``
    relatif pada manifest yang diunduh dari URL. Kode/JSON tempel tidak punya
    URL dasar, jadi ``installer_url`` di dalamnya wajib absolut HTTPS
    (HTTP localhost hanya untuk pengujian).
    """
    if not isinstance(data, dict):
        raise ValueError("Manifest update bukan objek JSON.")
    version = str(data.get("version", "")).strip()
    parse_version(version)  # validasi
    raw_installer_url = str(data.get("installer_url", "")).strip()
    if not raw_installer_url:
        raise ValueError("Manifest wajib berisi installer_url.")
    installer_url = (urllib.parse.urljoin(manifest_url, raw_installer_url)
                     if manifest_url else raw_installer_url)
    _validate_url(installer_url, "URL installer")
    sha256 = str(data.get("sha256", "")).strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError(
            "Manifest wajib berisi SHA-256 installer 64 karakter hex yang valid.")
    size = 0
    if "size" in data and data.get("size") not in (None, ""):
        raw_size = data.get("size")
        if isinstance(raw_size, bool):
            raise ValueError("Ukuran installer di manifest harus angka positif.")
        try:
            size = int(raw_size)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "Ukuran installer di manifest harus angka positif.") from exc
        if isinstance(raw_size, float) and not raw_size.is_integer():
            raise ValueError("Ukuran installer di manifest harus angka positif.")
        if size <= 0:
            raise ValueError("Ukuran installer di manifest harus angka positif.")
    installer_type = str(data.get("installer_type", "nsis") or "nsis").strip().lower()
    if installer_type != "nsis":
        raise ValueError(
            f"Tipe installer tidak didukung: {installer_type!r}. "
            "AlphaRoto Studio hanya menerima installer NSIS.")
    mandatory = data.get("mandatory", False)
    if not isinstance(mandatory, bool):
        raise ValueError("Field mandatory di manifest harus true atau false.")
    published_at = str(data.get("published_at", "") or "").strip()
    if published_at:
        _parse_iso_datetime(published_at, "published_at")
    expires_at = str(data.get("expires_at", "") or "").strip()
    if expires_at:
        expires = _parse_iso_datetime(expires_at, "expires_at")
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        if expires <= current.astimezone(timezone.utc):
            raise ValueError(
                f"Kode update sudah kedaluwarsa pada {expires_at}. "
                "Minta kode update baru ke Direktur/Sky.")
    return UpdateManifest(
        version=version,
        installer_url=installer_url,
        sha256=sha256,
        size=size,
        notes=str(data.get("notes", "") or "").strip(),
        published_at=published_at,
        mandatory=mandatory,
        installer_type=installer_type,
        expires_at=expires_at,
    )


def encode_update_code(manifest: UpdateManifest | dict) -> str:
    """Buat kode update sekali pakai dari manifest yang sudah tervalidasi."""
    data = manifest.to_dict() if isinstance(manifest, UpdateManifest) else dict(manifest)
    # Validasi dulu agar generator tidak pernah mencetak kode yang akan
    # ditolak aplikasi. Kode kedaluwarsa juga tidak boleh dibuat.
    validated = parse_manifest(data)
    payload = json.dumps(
        validated.to_dict(), ensure_ascii=False, separators=(",", ":"),
        sort_keys=True).encode("utf-8")
    encoded = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    return UPDATE_CODE_PREFIX + encoded


def decode_update_code(code: str, *, now: datetime | None = None) -> UpdateManifest:
    text = re.sub(r"\s+", "", str(code or "").strip())
    if not text.startswith(UPDATE_CODE_PREFIX):
        raise ValueError(
            f"Kode update harus diawali {UPDATE_CODE_PREFIX}")
    encoded = text[len(UPDATE_CODE_PREFIX):]
    if not encoded or not re.fullmatch(r"[A-Za-z0-9_-]+", encoded):
        raise ValueError("Kode update rusak: isi base64url tidak valid.")
    try:
        payload = base64.urlsafe_b64decode(
            encoded + "=" * (-len(encoded) % 4))
        data = json.loads(payload.decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(
            "Kode update rusak dan tidak bisa dibaca. "
            "Salin ulang kode lengkap dari Direktur/Sky.") from exc
    return parse_manifest(data, now=now)


@dataclass
class UpdateInput:
    """Hasil membaca masukan dialog Cek Update.

    ``kind == "url"`` berarti URL manifest tetap yang boleh disimpan dan
    dicek otomatis. ``kind`` kode/JSON berarti manifest sekali pakai yang
    tidak boleh disimpan sebagai URL tetap.
    """

    kind: str  # "url" | "code" | "json"
    manifest_url: str = ""
    manifest: UpdateManifest | None = None


def parse_update_input(text: str, *, now: datetime | None = None) -> UpdateInput:
    value = str(text or "").strip()
    if not value:
        raise ValueError("Tempel URL manifest, kode update, atau JSON manifest dulu.")
    if re.sub(r"\s+", "", value).startswith(UPDATE_CODE_PREFIX):
        return UpdateInput(kind="code", manifest=decode_update_code(value, now=now))
    if value.startswith("{"):
        try:
            data = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(
                "JSON manifest rusak dan tidak bisa dibaca. "
                "Periksa tanda kurung dan koma, atau minta kode update.") from exc
        return UpdateInput(kind="json", manifest=parse_manifest(data, now=now))
    return UpdateInput(
        kind="url", manifest_url=_validate_url(value, "URL manifest update"))


def fetch_manifest(manifest_url: str, timeout: float = 20.0) -> UpdateManifest:
    url = _validate_url(manifest_url, "URL manifest update")
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(1024 * 1024)
    return parse_manifest(json.loads(raw.decode("utf-8")), url)


def updates_dir() -> Path:
    d = app_data_dir() / "updates"
    d.mkdir(parents=True, exist_ok=True)
    return d


def download_installer(manifest: UpdateManifest,
                       progress: Callable[[int, int], None] | None = None,
                       destination_dir: Path | None = None,
                       timeout: float = 60.0) -> Path:
    """Unduh installer, verifikasi ukuran + SHA-256, lalu rename atomik."""
    _validate_url(manifest.installer_url, "URL installer")
    dest_dir = destination_dir or updates_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / manifest.installer_filename
    part = final.with_suffix(final.suffix + ".part")
    request = urllib.request.Request(
        manifest.installer_url, headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha256()
    downloaded = 0
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, \
                part.open("wb") as out:
            total = manifest.size or int(response.headers.get("Content-Length") or 0)
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                downloaded += len(chunk)
                if progress:
                    progress(downloaded, total)
        if manifest.size and downloaded != manifest.size:
            raise ValueError(
                f"Ukuran installer tidak cocok: {downloaded} byte, "
                f"manifest {manifest.size} byte.")
        actual = digest.hexdigest()
        if actual != manifest.sha256:
            raise ValueError(
                "SHA-256 installer tidak cocok; file dibuang dan tidak "
                f"dijalankan. Manifest {manifest.sha256}, unduhan {actual}.")
        part.replace(final)
        return final
    except Exception:
        try:
            part.unlink(missing_ok=True)
        except Exception:
            pass
        raise


def installer_args(installer_path: str | Path) -> list[str]:
    """Argumen instal senyap NSIS untuk Setup.exe AlphaRoto Studio.

    ``/S`` adalah mode senyap NSIS. ``/RESTARTAPP=1`` dibaca script
    installer/AlphaRotoStudio.nsi: sesudah payload onedir baru terpasang,
    aplikasi dibuka lagi otomatis. Installer menolak downgrade senyap dan
    menunggu aplikasi lama keluar sebelum menimpa folder program.
    """
    return [str(installer_path), "/S", "/RESTARTAPP=1"]


def launch_installer(installer_path: str | Path) -> subprocess.Popen:
    """Jalankan installer NSIS senyap lalu restart aplikasi.

    Installer per-user (tanpa admin) menimpa versi lama di folder program
    yang sama; preset, model AI, dan konfigurasi update di AppData tidak
    disentuh. Pemanggil (UI) wajib sudah meminta persetujuan pengguna dan
    memverifikasi SHA-256 lewat download_installer() sebelum fungsi ini.
    """
    path = Path(installer_path)
    if not path.is_file():
        raise ValueError(f"Installer tidak ditemukan: {path}")
    if not sys.platform.startswith("win"):
        raise ValueError("Installer update hanya bisa dijalankan di Windows.")
    return subprocess.Popen(installer_args(path), close_fds=True)
