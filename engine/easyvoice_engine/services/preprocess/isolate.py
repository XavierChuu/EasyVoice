"""Khử nhiễu bằng AI: Inworld Voice Isolator v1 (Apache-2.0, gói inworld-voice-isolation), 48 kHz, bản offline.

Nạp checkpoint từ thư mục model local (không để gói tự tải từ Hugging Face). isolate() giữ giọng nói ở tiền cảnh, bỏ
tiếng ồn / nhạc / tiếng vọng nền; strength < 1 trộn lại một phần nền để nghe tự nhiên hơn."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from ...core.errors import EngineError


class VoiceIsolator:
    name = "voice-isolator"

    def __init__(self, ckpt: Path, device: str) -> None:
        try:
            from inworld.voice_isolation import isolator as vi
        except ImportError as exc:
            raise EngineError("MODEL_MISSING", f"inworld-voice-isolation chưa được cài: {exc}") from exc
        network = vi.load_model(str(ckpt), device)
        self._iso = vi.VoiceIsolator(network, device=device, mode="offline")

    def isolate(self, audio: np.ndarray, sr: int, strength: float = 1.0) -> np.ndarray:
        """audio mono float32 → giọng đã tách nền, cùng sample rate và độ dài."""
        x = np.asarray(audio, np.float32)
        if not x.size:
            return x
        voice = self._iso.isolate(x, sr, output_sample_rate=sr)
        voice = np.asarray(voice.detach().cpu().numpy() if hasattr(voice, "detach") else voice, np.float32).reshape(-1)
        if len(voice) != len(x):
            voice = np.pad(voice, (0, max(0, len(x) - len(voice))))[: len(x)]
        strength = float(np.clip(strength, 0.0, 1.0))
        return voice if strength >= 1.0 else voice + (1.0 - strength) * (x - voice)
