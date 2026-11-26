"""Tách giọng khỏi nhạc nền bằng Mel-Band RoFormer (checkpoint vocals của Kimberley Jensen, MIT). Kiến trúc vendored
ở engine/third_party/roformer (ZFTurbo/Music-Source-Separation-Training, MIT); cấu hình = config_vocals_mel_band_roformer_kj.

Cùng interface với Separator (Demucs): separate(audio, sr) → (giọng, nhạc nền), mono float32 ở sample rate đầu vào.
Model chạy 44,1 kHz stereo theo chunk 8 s chồng nhau một nửa, ghép lại bằng cửa sổ có fade (như demix của MSST)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np

from .. import audio_io

SR = 44100
CHUNK = 352800  # 8 s
OVERLAP = 2
KJ_CONFIG = dict(
    dim=384, depth=6, stereo=True, num_stems=1, time_transformer_depth=1, freq_transformer_depth=1, num_bands=60,
    dim_head=64, heads=8, attn_dropout=0.0, ff_dropout=0.0, flash_attn=True, dim_freqs_in=1025, sample_rate=SR,
    stft_n_fft=2048, stft_hop_length=441, stft_win_length=2048, stft_normalized=False, mask_estimator_depth=2,
    multi_stft_resolution_loss_weight=1.0, multi_stft_resolutions_window_sizes=(4096, 2048, 1024, 512, 256),
    multi_stft_hop_size=147, multi_stft_normalized=False,
)


def _state_dict(obj):
    if isinstance(obj, dict) and "state_dict" in obj:
        obj = obj["state_dict"]
    return {k.removeprefix("model."): v for k, v in obj.items()} if isinstance(obj, dict) else obj


def _window(n: int, fade: int, first: bool, last: bool) -> np.ndarray:
    w = np.ones(n, np.float32)
    if not first:
        w[:fade] = np.linspace(0, 1, fade, dtype=np.float32)
    if not last:
        w[-fade:] = np.linspace(1, 0, fade, dtype=np.float32)
    return w


class RoformerSeparator:
    def __init__(self, ckpt: Path | None, device: str, config: dict | None = None) -> None:
        import torch

        from ..rvc import THIRD_PARTY  # noqa: F401 — đưa engine/third_party vào sys.path
        from roformer.mel_band_roformer import MelBandRoformer

        from ..weights import load_state

        cfg = dict(KJ_CONFIG, **(config or {}))
        self.chunk = int(cfg.pop("chunk", CHUNK))
        model = MelBandRoformer(**cfg)
        if ckpt is not None:  # None: trọng số ngẫu nhiên (test)
            model.load_state_dict(load_state(ckpt, _state_dict))
        self.model = model.eval().to(device)
        self.device = device
        self.sr = SR
        self._amp = device.startswith("cuda")
        self._torch = torch

    def separate(self, audio: np.ndarray, sr: int, on_progress: Callable[[float], None] | None = None
                 ) -> tuple[np.ndarray, np.ndarray]:
        torch = self._torch
        x = audio_io.resample(np.asarray(audio, np.float32), sr, SR)
        n = len(x)
        chunk = self.chunk
        step = chunk // OVERLAP
        fade = chunk // 10
        starts = list(range(0, max(1, n - chunk + step), step)) if n > chunk else [0]
        if starts[-1] + chunk < n:
            starts.append(n - chunk)
        out = np.zeros(n, np.float32)
        weight = np.zeros(n, np.float32)
        with torch.inference_mode(), torch.autocast("cuda", enabled=self._amp):
            for i, s in enumerate(starts):
                seg = x[s: s + chunk]
                part = np.zeros(chunk, np.float32)
                part[: len(seg)] = seg
                wav = torch.from_numpy(np.stack([part, part]))[None].to(self.device)
                y = self.model(wav)[0].float().mean(0).cpu().numpy()[: len(seg)]
                w = _window(len(seg), min(fade, len(seg) // 2), i == 0, i == len(starts) - 1)
                out[s: s + len(seg)] += y * w
                weight[s: s + len(seg)] += w
                if on_progress:
                    on_progress((i + 1) / len(starts))
        vocals = out / np.maximum(weight, 1e-6)
        acc = x - vocals
        return audio_io.resample(vocals, SR, sr), audio_io.resample(acc, SR, sr)
