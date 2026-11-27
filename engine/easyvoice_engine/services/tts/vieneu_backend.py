"""VieNeu-TTS v3 Turbo (pnnbao-ump, Apache-2.0) qua SDK `vieneu` (vendored, engine/third_party/vieneu), nạp hoàn toàn từ thư mục model local:
clone giọng từ ref 3–8 s, 48 kHz, tiếng Việt + tiếng Anh (đọc lẫn được). GPU: PyTorch (thư mục update/);
không có CUDA: ONNX Runtime trên CPU (onnx_update/). Codec MOSS-Audio-Tokenizer-Nano nằm trong moss/.

Không có `edit()` → không dùng cho Sửa lời của Edit Audio (registry chọn F5-TTS cho việc đó)."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import numpy as np

from ...core.errors import EngineError
from .. import audio_io

log = logging.getLogger(__name__)


class VieNeuBackend:
    sample_rate = 48000

    def __init__(self, model_dir: Path, device: str) -> None:
        os.environ.setdefault("HF_HUB_OFFLINE", "1")  # SDK có gọi Hub (đếm lượt tải) khi nạp — chặn, chỉ đọc local
        from ..rvc import THIRD_PARTY  # noqa: F401 — SDK vieneu vendored ở engine/third_party/vieneu

        try:
            from vieneu import Vieneu
        except ImportError as exc:
            raise EngineError("MODEL_MISSING", f"vieneu chưa được cài: {exc}") from exc
        for p in (model_dir / "update" / "model.safetensors", model_dir / "moss" / "config.json"):
            if not p.exists():
                raise EngineError("MODEL_MISSING", str(p))
        cuda = device.startswith("cuda")
        if cuda:
            self._tts = Vieneu(mode="v3turbo", backbone_repo=str(model_dir), moss_tokenizer=str(model_dir / "moss"),
                               device=device, backend="pytorch")
        else:
            # SDK không chuyển codec_dir xuống engine ONNX (mặc định tải codec từ Hub) → đưa vào qua partial,
            # chỉ trong lúc khởi tạo.
            from functools import partial

            from vieneu._v3_turbo_engine import onnx_runtime_lite as lite

            original = lite.OnnxV3LiteEngine
            lite.OnnxV3LiteEngine = partial(original, codec_dir=str(model_dir / "moss-onnx"))
            try:
                self._tts = Vieneu(mode="v3turbo", backbone_repo=str(model_dir), device="cpu", backend="onnx",
                                   onnx_dir=str(model_dir / "onnx_update"))
            finally:
                lite.OnnxV3LiteEngine = original
        self.device = device

    def synthesize(self, text: str, ref_audio: Path, ref_text: str, speed: float, seed: int) -> np.ndarray:
        """ref_text không cần (VieNeu clone theo âm sắc + mã âm thanh của ref). speed: co giãn thời gian sau khi đọc."""
        import torch

        torch.manual_seed(seed)
        np.random.seed(seed % (2 ** 32))
        wav = self._tts.infer(text, ref_audio=str(ref_audio), apply_watermark=False)
        wav = np.asarray(wav, dtype=np.float32).reshape(-1)
        if not np.isfinite(wav).all():
            raise EngineError("UNKNOWN", "VieNeu trả audio lỗi (NaN)")
        return audio_io.time_stretch(wav, self.sample_rate, speed)
