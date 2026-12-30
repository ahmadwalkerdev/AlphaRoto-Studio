"""Tes jalur update sementara seperti Sky: kode sekali pakai + JSON mentah."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHA = hashlib.sha256(b"installer").hexdigest()


def manifest_data(**overrides):
    data = {
        "version": "1.3.1",
        "installer_url": "https://example.com/tmp/AlphaRotoStudio-Setup-1.3.1.exe",
        "sha256": SHA,
        "size": 9,
        "notes": "Masking Detail E/F",
        "published_at": "2026-12-30T06:30:00+00:00",
        "mandatory": False,
        "installer_type": "nsis",
        "expires_at": "2027-01-02T06:30:00+00:00",
    }
    data.update(overrides)
    return data


def test_update_code_roundtrip():
    from alpha_roto.core.updater import (UPDATE_CODE_PREFIX, decode_update_code,
                                         encode_update_code, parse_update_input)

    code = encode_update_code(manifest_data())
    assert code.startswith(UPDATE_CODE_PREFIX)
    manifest = decode_update_code(code)
    assert manifest.version == "1.3.1"
    assert manifest.sha256 == SHA
    assert manifest.size == 9
    assert manifest.installer_type == "nsis"
    assert manifest.expires_at == "2027-01-02T06:30:00+00:00"

    parsed = parse_update_input(code)
    assert parsed.kind == "code"
    assert parsed.manifest_url == ""  # sekali pakai, tidak disimpan tetap
    assert parsed.manifest.version == "1.3.1"


def test_raw_json_manifest_input():
    from alpha_roto.core.updater import parse_update_input

    parsed = parse_update_input(json.dumps(manifest_data()))
    assert parsed.kind == "json"
    assert parsed.manifest_url == ""
    assert parsed.manifest.installer_url.endswith("AlphaRotoStudio-Setup-1.3.1.exe")


def test_manifest_url_input_stays_url():
    from alpha_roto.core.updater import parse_update_input

    url = "https://example.com/releases/latest/download/update.json"
    parsed = parse_update_input(url)
    assert parsed.kind == "url"
    assert parsed.manifest_url == url
    assert parsed.manifest is None


def test_expired_code_rejected():
    from alpha_roto.core.updater import decode_update_code, encode_update_code

    # Encode dengan masa berlaku yang masih hidup relatif terhadap jam tes
    # tidak dipakai di sini: buat kode lewat payload manual agar bisa
    # menguji penolakan kedaluwarsa pada waktu tertentu.
    import base64

    payload = json.dumps(manifest_data(
        expires_at="2026-12-30T06:00:00+00:00")).encode("utf-8")
    code = "ALPHAROTO-UPDATE-v1:" + base64.urlsafe_b64encode(
        payload).decode("ascii").rstrip("=")
    with pytest.raises(ValueError, match="kedaluwarsa"):
        decode_update_code(
            code, now=datetime(2026, 12, 30, 6, 30, tzinfo=timezone.utc))
    # Kode yang sama masih diterima sebelum kedaluwarsa.
    manifest = decode_update_code(
        code, now=datetime(2026, 12, 30, 5, 30, tzinfo=timezone.utc))
    assert manifest.version == "1.3.1"
    assert encode_update_code(manifest_data())  # jalur normal tetap jalan


def test_http_installer_and_bad_hash_and_corrupt_code_rejected():
    from alpha_roto.core.updater import parse_manifest, parse_update_input

    with pytest.raises(ValueError, match="HTTPS"):
        parse_manifest(manifest_data(
            installer_url="http://example.com/setup.exe"))
    # HTTP localhost tetap boleh untuk pengujian.
    local = parse_manifest(manifest_data(
        installer_url="http://localhost:8765/setup.exe"))
    assert local.installer_url.startswith("http://localhost")

    with pytest.raises(ValueError, match="SHA-256"):
        parse_manifest(manifest_data(sha256="bukan-hash"))
    with pytest.raises(ValueError, match="positif"):
        parse_manifest(manifest_data(size=0))
    with pytest.raises(ValueError, match="NSIS"):
        parse_manifest(manifest_data(installer_type="inno"))
    with pytest.raises(ValueError, match="rusak"):
        parse_update_input("ALPHAROTO-UPDATE-v1:bukan-base64!!!")
    with pytest.raises(ValueError, match="rusak"):
        parse_update_input("{json rusak")


def test_make_update_code_generator_roundtrip(tmp_path):
    from alpha_roto.core.updater import decode_update_code

    installer = tmp_path / "AlphaRotoStudio-Setup-1.3.1.exe"
    payload = b"fake-nsis-installer"
    installer.write_bytes(payload)
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "make_update_code.py"),
         "--installer", str(installer),
         "--installer-url",
         "https://example.com/tmp/AlphaRotoStudio-Setup-1.3.1.exe",
         "--version", "1.3.1",
         "--valid-days", "2",
         "--notes", "Masking Detail E/F"],
        capture_output=True, text=True, check=True)
    code = [line.strip() for line in result.stdout.splitlines()
            if line.startswith("ALPHAROTO-UPDATE-v1:")][0]
    manifest = decode_update_code(code)
    assert manifest.version == "1.3.1"
    assert manifest.size == len(payload)
    assert manifest.sha256 == hashlib.sha256(payload).hexdigest()
    assert manifest.expires_at
    assert "SHA-256" in result.stdout


def test_make_update_code_from_existing_manifest(tmp_path):
    from alpha_roto.core.updater import decode_update_code

    manifest_path = tmp_path / "update.json"
    manifest_path.write_text(json.dumps(manifest_data(
        installer_url="AlphaRotoStudio-Setup-1.3.1.exe")), encoding="utf-8")
    expires = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "make_update_code.py"),
         "--manifest", str(manifest_path),
         "--installer-url",
         "https://example.com/tmp/AlphaRotoStudio-Setup-1.3.1.exe",
         "--expires-at", expires],
        capture_output=True, text=True, check=True)
    code = [line.strip() for line in result.stdout.splitlines()
            if line.startswith("ALPHAROTO-UPDATE-v1:")][0]
    assert decode_update_code(code).expires_at == expires
