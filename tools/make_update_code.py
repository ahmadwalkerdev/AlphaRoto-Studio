"""Buat kode update sementara AlphaRoto Studio dari installer NSIS.

Script ini TIDAK mengunggah file apa pun. Direktur mengunggah Setup.exe ke
penyimpanan sementara terlebih dahulu, lalu menjalankan contoh:

  python tools/make_update_code.py \
    --installer dist-installer/AlphaRotoStudio-Setup-1.3.1.exe \
    --installer-url https://contoh.invalid/AlphaRotoStudio-Setup-1.3.1.exe \
    --version 1.3.1 \
    --valid-days 2 \
    --notes "Masking Detail Kabel/Panel E/F"

Atau dari update.json yang sudah dibuat build_installer.bat:

  python tools/make_update_code.py \
    --manifest dist-installer/update.json \
    --installer-url https://contoh.invalid/AlphaRotoStudio-Setup-1.3.1.exe \
    --valid-days 2

Kode ALPHAROTO-UPDATE-v1:... yang dicetak ditempel Ahmad lewat tombol
Cek Update. Siapa pun pemegang kode/link bisa mengunduh installer selama
belum kedaluwarsa, jadi jangan disebar publik.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Izinkan dijalankan dari root source maupun folder tools/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alpha_roto.core.updater import encode_update_code, parse_manifest  # noqa: E402


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Buat kode update sementara AlphaRoto Studio (tanpa unggah).")
    parser.add_argument("--installer", default="",
                        help="File Setup.exe lokal untuk dihitung size + SHA-256")
    parser.add_argument("--manifest", default="",
                        help="update.json yang sudah ada sebagai sumber manifest")
    parser.add_argument("--installer-url", default="",
                        help="URL HTTPS installer hasil unggahan sementara")
    parser.add_argument("--version", default="",
                        help="Versi rilis, wajib bila tanpa --manifest")
    parser.add_argument("--notes", default="",
                        help="Catatan rilis; menimpa notes dari --manifest bila diisi")
    parser.add_argument("--expires-at", default="",
                        help="Masa berlaku ISO-8601, contoh 2027-01-02T13:00:00+07:00")
    parser.add_argument("--valid-days", type=float, default=0,
                        help="Masa berlaku dalam hari dari sekarang")
    parser.add_argument("--mandatory", action="store_true",
                        help="Tandai update sebagai mandatory")
    args = parser.parse_args()

    if not args.installer and not args.manifest:
        parser.error("isi --installer dan/atau --manifest")
    if args.expires_at and args.valid_days:
        parser.error("pilih salah satu: --expires-at atau --valid-days")
    if args.valid_days < 0:
        parser.error("--valid-days tidak boleh negatif")

    data: dict = {}
    if args.manifest:
        manifest_path = Path(args.manifest)
        if not manifest_path.is_file():
            parser.error(f"Manifest tidak ditemukan: {manifest_path}")
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            parser.error(f"Manifest tidak bisa dibaca: {exc}")
        if not isinstance(data, dict):
            parser.error("Manifest harus berupa objek JSON")

    installer = Path(args.installer) if args.installer else None
    if installer is not None:
        if not installer.is_file():
            parser.error(f"Installer tidak ditemukan: {installer}")
        actual_sha = sha256_of(installer)
        actual_size = installer.stat().st_size
        if data.get("sha256") and str(data["sha256"]).lower() != actual_sha:
            parser.error("SHA-256 installer tidak cocok dengan --manifest")
        if data.get("size") and int(data["size"]) != actual_size:
            parser.error("Ukuran installer tidak cocok dengan --manifest")
        data["sha256"] = actual_sha
        data["size"] = actual_size

    if args.version:
        data["version"] = args.version
    if not data.get("version"):
        parser.error("--version wajib bila manifest tidak berisi version")
    if args.installer_url:
        data["installer_url"] = args.installer_url
    if not data.get("installer_url"):
        parser.error(
            "--installer-url wajib: unggah Setup.exe dulu ke penyimpanan "
            "sementara, lalu masukkan URL HTTPS-nya")
    if args.notes:
        data["notes"] = args.notes
    if args.mandatory:
        data["mandatory"] = True
    data.setdefault("published_at", datetime.now(timezone.utc).isoformat())
    data["installer_type"] = "nsis"
    if args.expires_at:
        data["expires_at"] = args.expires_at
    elif args.valid_days:
        expires = datetime.now(timezone.utc) + timedelta(days=args.valid_days)
        data["expires_at"] = expires.isoformat()

    try:
        manifest = parse_manifest(data)
        code = encode_update_code(manifest)
    except ValueError as exc:
        parser.error(str(exc))

    print(f"Versi      : {manifest.version}")
    print(f"Installer  : {manifest.installer_url}")
    print(f"Ukuran     : {manifest.size} byte")
    print(f"SHA-256    : {manifest.sha256}")
    if manifest.expires_at:
        print(f"Kedaluwarsa: {manifest.expires_at}")
    print("Kode update (tempel lewat tombol Cek Update):")
    print(code)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
