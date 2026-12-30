"""Unit tests core AlphaRoto Studio (tanpa GUI, tanpa model AI)."""
import numpy as np
import pytest

from alpha_roto.core import chroma
from alpha_roto.core.ffmpeg_tools import build_export_command, unique_output_path
from alpha_roto.core.rvm import (MODEL_MD5, MODEL_URLS, auto_downsample,
                                   build_rvm_feeds, onnx_input_dtype)
from alpha_roto.core.settings import (ProcessingSettings, hex_to_rgb,
                                      load_preset, rgb_to_hex, save_preset)
from alpha_roto.core.video import collect_videos, estimate_seconds, VideoInfo
from pathlib import Path


def solid(bgr, h=40, w=60):
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:] = bgr
    return img


def test_key_alpha_green_background_zero_red_foreground_one():
    frame = solid((0, 177, 0))          # hijau BGR
    frame[10:30, 20:40] = (0, 0, 220)   # kotak merah
    alpha = chroma.key_alpha(frame, (0, 177, 0), 0.10, 0.12)
    assert alpha[0, 0] < 0.02
    assert alpha[20, 30] > 0.98


def test_key_alpha_magenta():
    frame = solid((255, 0, 255))
    frame[5:15, 5:15] = (200, 200, 200)
    alpha = chroma.key_alpha(frame, (255, 0, 255), 0.10, 0.12)
    assert alpha[0, 0] < 0.02
    assert alpha[10, 10] > 0.9


def test_despill_reduces_green_excess():
    frame = solid((80, 220, 80))  # foreground kehijauan
    out, spill = chroma.despill(frame, (0, 177, 0), 1.0)
    assert out[0, 0, 1] <= 81
    assert spill[0, 0] > 0.4
    out0, spill0 = chroma.despill(frame, (0, 177, 0), 0.0)
    assert out0[0, 0, 1] == 220 and spill0.max() == 0


def test_erode_dilate_feather():
    alpha = np.zeros((41, 41), dtype=np.float32)
    alpha[10:31, 10:31] = 1.0
    eroded = chroma.adjust_edges(alpha, -2, 0)
    dilated = chroma.adjust_edges(alpha, 2, 0)
    assert eroded.sum() < alpha.sum() < dilated.sum()
    feathered = chroma.adjust_edges(alpha, 0, 2.0)
    assert 0.0 < feathered[10, 20] < 1.0  # tepi jadi transisi


def test_temporal_stabilizer_damps_flicker_not_motion():
    stab = chroma.TemporalStabilizer(0.5)
    a = np.full((10, 10), 0.50, dtype=np.float32)
    stab(a)
    flicker = stab(np.full((10, 10), 0.56, dtype=np.float32))
    assert 0.50 < flicker.mean() < 0.56  # diredam
    motion = stab(np.ones((10, 10), dtype=np.float32))
    assert motion.mean() > 0.9           # gerakan besar diikuti


def test_hybrid_preserves_confident_foreground_cleans_background():
    ai = np.zeros((20, 20), dtype=np.float32)
    ai[5:15, 5:15] = 0.97      # foreground yakin (mis. teks UI)
    ai[0:3, :] = 0.45          # halo ragu di background
    key = np.ones((20, 20), dtype=np.float32)
    key[0:3, :] = 0.0          # warna background yakin
    out = chroma.hybrid_alpha(ai, key)
    assert out[10, 10] > 0.95   # tidak digerogoti key
    assert out[1, 10] < 0.10    # halo dibersihkan


def test_compose_rgba_alpha_channel():
    rgba = chroma.compose_rgba(solid((10, 20, 30)), np.full((40, 60), 0.5, np.float32))
    assert rgba.shape == (40, 60, 4)
    assert rgba[0, 0].tolist() == [30, 20, 10, 128]


def test_preset_roundtrip_and_validation(tmp_path):
    s = ProcessingSettings(mode="hybrid", key_color="#ff00ff", crf=22)
    path = save_preset(s, tmp_path / "preset.json")
    loaded = load_preset(path)
    assert loaded.mode == "hybrid" and loaded.key_color == "#ff00ff" and loaded.crf == 22
    bad = ProcessingSettings.from_dict({"mode": "ngawur", "crf": 999, "aneh": 1})
    assert bad.mode == "chroma" and bad.crf == 63
    assert load_preset(tmp_path / "tidak-ada.json").mode == "chroma"


def test_hex_helpers():
    assert hex_to_rgb("#00b140") == (0, 177, 64)
    assert rgb_to_hex((0, 177, 64)) == "#00b140"
    with pytest.raises(ValueError):
        hex_to_rgb("hijau")


def test_unique_output_path_never_overwrites(tmp_path):
    src = tmp_path / "klip.mp4"
    src.write_bytes(b"x")
    s = ProcessingSettings(export_format="webm")
    first = unique_output_path(src, s)
    assert first.name == "klip_alpha.webm"
    first.write_bytes(b"y")
    assert unique_output_path(src, s).name == "klip_alpha_2.webm"
    s2 = ProcessingSettings(export_format="png")
    assert unique_output_path(src, s2).name == "klip_alpha"


def test_ffmpeg_commands_alpha_formats():
    s = ProcessingSettings(export_format="webm", crf=18, bitrate_kbps=0)
    cmd = build_export_command("ffmpeg", s, Path("in.mp4"), Path("out.webm"),
                               641, 361, 30.0, with_audio=True)
    joined = " ".join(cmd)
    assert "libvpx-vp9" in joined and "yuva420p" in joined
    assert "pad=ceil(iw/2)*2" in joined and "format=yuva420p" in joined
    assert "libopus" in joined
    assert "-b:v 0" in joined and "-crf 18" in joined

    s2 = ProcessingSettings(export_format="webm", crf=20, bitrate_kbps=4000)
    cmd2 = " ".join(build_export_command("ffmpeg", s2, Path("in.mp4"),
                                         Path("o.webm"), 640, 360, 30, False))
    assert "-b:v 4000k" in cmd2 and "libopus" not in cmd2

    s3 = ProcessingSettings(export_format="mov")
    cmd3 = " ".join(build_export_command("ffmpeg", s3, Path("in.mp4"),
                                         Path("o.mov"), 640, 360, 30, True))
    assert "prores_ks" in cmd3 and "4444" in cmd3 and "yuva444p10le" in cmd3
    assert "pcm_s16le" in cmd3


def test_collect_videos_recursive_and_filter(tmp_path):
    (tmp_path / "a.mp4").write_bytes(b"x")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "b.MOV").write_bytes(b"x")
    (sub / "c.txt").write_bytes(b"x")
    assert len(collect_videos([tmp_path], recursive=True)) == 2
    assert len(collect_videos([tmp_path], recursive=False)) == 1


def test_estimate_and_downsample():
    info = VideoInfo(Path("x.mp4"), 1920, 1080, 30.0, 300)
    assert estimate_seconds(info, "ai", "cpu") > estimate_seconds(info, "chroma")
    assert auto_downsample(640, 360) == 1.0
    assert auto_downsample(1920, 1080) == 0.25
    assert auto_downsample(3840, 2160) == 0.125


def test_model_urls_official_and_md5_known():
    assert MODEL_URLS["fp16"].startswith(
        "https://github.com/PeterL1n/RobustVideoMatting/releases/")
    assert MODEL_MD5["fp16"] == "f8c8ae3ed12f3d6ba09211b58a406a28"
    assert "fp32" not in MODEL_MD5  # checksum FP32 tidak dikarang


def test_alpha_player_probe_parse_prores_alpha_and_opaque():
    from alpha_roto.core.alpha_player import parse_ffmpeg_probe

    alpha_text = """
Duration: 00:00:02.00, start: 0.000000, bitrate: 1000 kb/s
  Stream #0:0(und): Video: prores (ap4h / 0x68347061), yuva444p12le(tv, bt709), 640x360, 30 fps, 30 tbr
  Stream #0:1(und): Audio: pcm_s16le, 48000 Hz, stereo
"""
    info = parse_ffmpeg_probe(Path("hasil.mov"), alpha_text)
    assert info.codec == "prores" and info.pixel_format == "yuva444p12le"
    assert info.has_alpha_stream and info.has_audio
    assert info.width == 640 and info.height == 360 and info.frame_count == 60

    opaque_text = """
Duration: 00:00:01.50, start: 0.000000, bitrate: 1000 kb/s
  Stream #0:0: Video: h264 (High), yuv420p, 320x240, 24 fps
"""
    info2 = parse_ffmpeg_probe(Path("biasa.mp4"), opaque_text)
    assert not info2.has_alpha_stream and not info2.has_audio


def test_alpha_player_checker_composite_and_verdicts():
    from alpha_roto.core.alpha_player import (analyze_alpha,
                                              composite_over_background,
                                              make_background)

    rgba = np.zeros((40, 60, 4), dtype=np.uint8)
    rgba[:, :, :3] = (0, 255, 0)          # RGB background lama hijau
    rgba[10:30, 20:40, :3] = (255, 0, 0)  # subjek merah
    rgba[10:30, 20:40, 3] = 255          # hanya subjek opaque

    checker = make_background("checker_light", 60, 40, checker_size=10)
    assert checker.shape == (40, 60, 3)
    assert not np.array_equal(checker[0, 0], checker[0, 15])
    comp = composite_over_background(rgba, checker)
    assert comp[0, 0].tolist() == checker[0, 0].tolist()  # checker tembus
    assert comp[20, 30].tolist() == [255, 0, 0]           # subjek utuh

    green = make_background("green", 60, 40)
    assert green[0, 0].tolist() == [0, 177, 64]
    stats = analyze_alpha(rgba, has_alpha_stream=True)
    assert stats.verdict == "Background hilang bersih" and stats.level == "good"
    assert stats.transparent_pct > 80 and stats.corner_alpha == 0

    opaque = rgba.copy()
    opaque[:, :, 3] = 255
    stats2 = analyze_alpha(opaque, has_alpha_stream=True)
    assert stats2.level == "bad" and "belum hilang" in stats2.verdict
    stats3 = analyze_alpha(opaque, has_alpha_stream=False)
    assert stats3.verdict == "Tidak ada alpha channel"


def test_alpha_player_vp9_decode_uses_libvpx_for_alpha():
    from alpha_roto.core.alpha_player import (AlphaVideoInfo,
                                              build_decode_command)

    info = AlphaVideoInfo(Path("hasil.webm"), 640, 360, 30.0, 2.0,
                          "vp9", "yuva420p", True, False)
    cmd = build_decode_command("ffmpeg", info, start_s=1.0)
    assert cmd[cmd.index("-c:v") + 1] == "libvpx-vp9"
    assert cmd.index("-c:v") < cmd.index("-i")
    assert "rgba" in cmd


def test_alpha_player_webm_alpha_mode_metadata_detected():
    from alpha_roto.core.alpha_player import parse_ffmpeg_probe

    text = """
Duration: 00:00:01.51, start: 0.000000, bitrate: 99 kb/s
  Stream #0:0: Video: vp9 (Profile 0), yuv420p(tv, progressive), 320x180, 30 fps
    Metadata:
      alpha_mode      : 1
  Stream #0:1: Audio: opus, 48000 Hz, mono
"""
    info = parse_ffmpeg_probe(Path("hasil.webm"), text)
    assert info.has_alpha_stream
    assert info.pixel_format.startswith("yuva420p")


def test_updater_version_compare_and_manifest_validation():
    import hashlib

    from alpha_roto.core.updater import (is_newer_version, parse_manifest,
                                         parse_version)

    assert parse_version("v1.2.0") == (1, 2, 0)
    assert is_newer_version("1.2.0", "1.1.9")
    assert is_newer_version("1.2", "1.1.9")
    assert not is_newer_version("1.2.0", "1.2.0")
    assert not is_newer_version("1.1.9", "1.2.0")

    sha = hashlib.sha256(b"installer").hexdigest()
    manifest = parse_manifest(
        {"version": "1.3.1", "installer_url": "AlphaRotoStudio-Setup-1.3.1.exe",
         "sha256": sha, "size": 9, "notes": "Baru"},
        "https://example.com/releases/latest/download/update.json")
    assert manifest.installer_url == (
        "https://example.com/releases/latest/download/"
        "AlphaRotoStudio-Setup-1.3.1.exe")
    assert manifest.installer_filename == "AlphaRotoStudio-Setup-1.3.1.exe"

    with pytest.raises(ValueError):
        parse_manifest({"version": "1.3.1",
                        "installer_url": "http://example.com/setup.exe",
                        "sha256": sha},
                       "https://example.com/update.json")
    with pytest.raises(ValueError):
        parse_manifest({"version": "1.3.1",
                        "installer_url": "https://example.com/setup.exe",
                        "sha256": "bukan-hash"},
                       "https://example.com/update.json")


def test_updater_download_verifies_sha256(tmp_path):
    import hashlib

    from alpha_roto.core.updater import UpdateManifest, download_installer

    payload = b"fake-installer-bytes"
    source = tmp_path / "AlphaRotoStudio-Setup-9.9.9.exe"
    source.write_bytes(payload)
    manifest = UpdateManifest(
        version="9.9.9", installer_url=source.as_uri(),
        sha256=hashlib.sha256(payload).hexdigest(), size=len(payload))
    seen = []
    out = download_installer(manifest, progress=lambda d, t: seen.append((d, t)),
                             destination_dir=tmp_path / "updates")
    assert out.read_bytes() == payload and seen[-1] == (len(payload), len(payload))

    bad = UpdateManifest(version="9.9.9", installer_url=source.as_uri(),
                         sha256="0" * 64, size=len(payload))
    with pytest.raises(ValueError, match="SHA-256"):
        download_installer(bad, destination_dir=tmp_path / "updates2")
    assert not list((tmp_path / "updates2").glob("*.part"))


def test_update_config_roundtrip(tmp_path):
    from alpha_roto.core.updater import (UpdateConfig, load_update_config,
                                         save_update_config)

    path = tmp_path / "update_config.json"
    save_update_config(UpdateConfig(
        manifest_url="https://example.com/update.json", auto_check=False), path)
    loaded = load_update_config(path)
    assert loaded.manifest_url == "https://example.com/update.json"
    assert loaded.auto_check is False


def test_rvm_fp16_feeds_follow_per_input_onnx_types():
    # Metadata model resmi rvm_mobilenetv3_fp16.onnx: src/states FP16,
    # downsample_ratio FP32. Regresi 1.3.1 mengirim ratio FP16 sehingga
    # ONNX Runtime menolak INVALID_ARGUMENT.
    input_types = {
        "src": "tensor(float16)",
        "r1i": "tensor(float16)", "r2i": "tensor(float16)",
        "r3i": "tensor(float16)", "r4i": "tensor(float16)",
        "downsample_ratio": "tensor(float)",
    }
    states = [np.zeros((1, 2, 3, 4), dtype=np.float32), None, None, None]
    feeds = build_rvm_feeds(solid((10, 20, 30), 8, 8), states, 0.5,
                            input_types)
    assert feeds["src"].dtype == np.float16
    for name in ("r1i", "r2i", "r3i", "r4i"):
        assert feeds[name].dtype == np.float16
    assert feeds["downsample_ratio"].dtype == np.float32
    assert feeds["downsample_ratio"].tolist() == [0.5]
    assert onnx_input_dtype("tensor(float)") == np.dtype(np.float32)
    with pytest.raises(ValueError):
        onnx_input_dtype("tensor(string)")
