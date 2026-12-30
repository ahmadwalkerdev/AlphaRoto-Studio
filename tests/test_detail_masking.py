"""Unit tests masking detail dua jalur Hybrid + Chroma (E/F)."""
import numpy as np

from alpha_roto.core import chroma
from alpha_roto.core.pipeline import matte_frame_with_ai_alpha
from alpha_roto.core.settings import (ProcessingSettings,
                                      apply_white_avatar_cable_preset)


def detail_frame():
    """Background putih, kaus putih, kabel berwarna/gelap, area pucat."""
    frame = np.full((80, 120, 3), 255, dtype=np.uint8)  # putih BGR
    frame[10:35, 10:40] = (245, 245, 245)       # kaus putih
    frame[10:35, 50:70] = (180, 40, 20)         # kabel berwarna
    frame[45:70, 50:70] = (30, 30, 30)          # kabel gelap
    frame[45:70, 85:110] = (250, 248, 245)      # pucat nyaris key
    return frame


def test_detail_rescue_white_background_and_shirt_not_holed():
    frame = detail_frame()
    base = np.zeros((80, 120), dtype=np.float32)
    base[10:35, 10:40] = 0.97                   # Hybrid yakin kaus
    base[10:35, 50:70] = 0.10                   # AI melewatkan kabel
    base[45:70, 50:70] = 0.10
    detail = np.zeros((80, 120), dtype=np.float32)
    detail[10:35, 50:70] = 1.0                  # Chroma melihat kabel
    detail[45:70, 50:70] = 1.0
    detail[45:70, 85:110] = 1.0                 # klaim Chroma di area pucat

    out = chroma.detail_rescue_alpha(
        frame, base, detail, (255, 255, 255), strength=0.92,
        level="balanced")

    assert out[0, 0] == 0.0                     # background tetap transparan
    assert out[20, 25] == np.float32(0.97)      # kaus tidak dibolongi
    assert out[20, 60] > 0.80                   # kabel berwarna diselamatkan
    assert out[57, 60] > 0.80                   # kabel gelap diselamatkan
    assert out[57, 97] < 0.20                   # pucat dekat key tidak dibuka


def test_detail_strong_level_opens_mask_earlier_than_balanced():
    frame = np.full((40, 40, 3), 255, dtype=np.uint8)
    frame[10:30, 10:30] = (240, 225, 210)       # biru-abu pucat BGR
    balanced = chroma.detail_rescue_mask(frame, (255, 255, 255), "balanced")
    strong = chroma.detail_rescue_mask(frame, (255, 255, 255), "strong")
    assert balanced[20, 20] < 0.01
    assert strong[20, 20] > balanced[20, 20] + 0.03


def test_pipeline_detail_off_does_not_change_hybrid_alpha():
    frame = detail_frame()
    ai = np.zeros((80, 120), dtype=np.float32)
    ai[10:35, 10:40] = 0.97
    ai[10:35, 50:70] = 0.10
    settings = apply_white_avatar_cable_preset(ProcessingSettings())
    settings.detail_rescue = False
    _fg, alpha_off, _spill = matte_frame_with_ai_alpha(frame, settings, ai)

    settings.detail_rescue = True
    _fg, alpha_on, _spill = matte_frame_with_ai_alpha(frame, settings, ai)

    assert alpha_off[0, 0] < 0.02
    assert alpha_off[20, 25] > 0.90
    assert alpha_off[20, 60] < 0.35
    assert alpha_on[0, 0] < 0.02
    assert alpha_on[20, 25] >= alpha_off[20, 25]
    assert alpha_on[20, 60] > 0.75


def test_old_preset_without_detail_fields_still_loads():
    settings = ProcessingSettings.from_dict({
        "mode": "hybrid", "key_color": "#ffffff", "similarity": 0.07,
    })
    assert settings.detail_rescue is False
    assert settings.detail_level == "balanced"
    assert settings.detail_strength == 0.92
    assert settings.detail_similarity == 0.12
    assert settings.detail_smoothness == 0.08

    invalid = ProcessingSettings.from_dict({"detail_level": "ngawur"})
    assert invalid.detail_level == "balanced"


def test_white_avatar_cable_preset_exact_and_preserves_user_choices():
    settings = ProcessingSettings(
        model_path="model-saya.onnx", provider="cpu",
        output_dir="hasil-saya", keep_audio=False, crf=24)
    apply_white_avatar_cable_preset(settings)

    assert settings.mode == "hybrid"
    assert settings.key_color == "#ffffff"
    assert settings.similarity == 0.07
    assert settings.smoothness == 0.10
    assert settings.despill == 0.15
    assert settings.feather_px == 0.7
    assert settings.edge_adjust == 0
    assert settings.temporal == 0.45
    assert settings.downsample == 0.0
    assert settings.detail_rescue is True
    assert settings.detail_level == "balanced"
    assert settings.detail_strength == 0.92
    assert settings.detail_similarity == 0.12
    assert settings.detail_smoothness == 0.08
    assert settings.export_format == "mov"
    # Pilihan pengguna yang tidak berkaitan tidak dihapus preset.
    assert settings.model_path == "model-saya.onnx"
    assert settings.provider == "cpu"
    assert settings.output_dir == "hasil-saya"
    assert settings.keep_audio is False
    assert settings.crf == 24
