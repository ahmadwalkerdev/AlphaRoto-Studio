"""Buat update.json untuk updater AlphaRoto Studio dari installer NSIS.

Contoh rilis GitHub:
  python tools/make_update_manifest.py \
    --installer dist-installer/AlphaRotoStudio-Setup-1.3.1.exe \
    --version 1.3.1 \
    --base-url https://github.com/ahmadwalkerdev/AlphaRoto-Studio/releases/download/v1.3.1 \
    --notes "Installer NSIS + update dari dalam aplikasi"
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--installer", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--base-url", default="",
                        help="URL folder rilis; kosong = nama file relatif")
    parser.add_argument("--notes", default="")
    parser.add_argument("--output", default="dist-installer/update.json")
    args = parser.parse_args()

    installer = Path(args.installer)
    if not installer.is_file():
        parser.error(f"Installer tidak ditemukan: {installer}")
    digest = hashlib.sha256()
    with installer.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 256), b""):
            digest.update(chunk)
    base = args.base_url.rstrip("/")
    installer_url = f"{base}/{installer.name}" if base else installer.name
    manifest = {
        "version": args.version,
        "installer_url": installer_url,
        "sha256": digest.hexdigest(),
        "size": installer.stat().st_size,
        "notes": args.notes,
        "published_at": datetime.now(timezone.utc).isoformat(),
        "mandatory": False,
        "installer_type": "nsis",
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Manifest: {output}")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
