"""VoxCPM2 (OpenBMB, Apache-2.0): TTS 2B tham số, 30 ngôn ngữ, 48 kHz. Mã suy luận vendored ở engine/third_party/voxcpm
(chỉ model/ + modules/, bỏ core.py / cli / training để không kéo funasr, modelscope, gradio).

Clone giọng: có transcript của ref → chế độ "nối tiếp" (prompt_wav + prompt_text) kèm ref_audio, giống giọng nhất;
không có transcript → chỉ theo âm sắc (reference_wav). Prompt của mỗi giọng được mã hóa một lần rồi dùng lại cho
mọi câu. Không có edit() → không dùng cho Sửa lời của Edit Audio."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import numpy as np

from ...core.errors import EngineError
from .. import audio_io

log = logging.getLogger(__name__)


class VoxCPMBackend:
    sample_rate = 48000

    def __init__(self, model_dir: Path, device: str, inference_steps: int = 10) -> None:
        os.environ.setdefault("TQDM_DISABLE", "1")  # thanh tiến độ của từng bước sinh → không ghi vào log engine
        from ..rvc import THIRD_PARTY  # noqa: F401 — đưa engine/third_party vào sys.path

        try:
            from voxcpm.model.utils import next_and_close
            from voxcpm.model.voxcpm2 import VoxCPM2Model
        except ImportError as exc:
            raise EngineError("MODEL_MISSING", f"thiếu thư viện cho VoxCPM2: {exc}") from exc
        for p in (model_dir / "model.safetensors", model_dir / "audiovae.pth", model_dir / "tokenizer.json"):
            if not p.exists():
                raise EngineError("MODEL_MISSING", str(p))
        dev = "cuda" if device.startswith("cuda") else device
        # optimize=False: torch.compile cần Triton (không có trên Windows) và mất vài phút lần đầu
        self.model = VoxCPM2Model.from_local(str(model_dir), optimize=False, device=dev)
        self.sample_rate = int(self.model.sample_rate)
        self.steps = inference_steps
        self._next = next_and_close
        self._prompts: dict[tuple, object] = {}

    def _prompt(self, ref_audio: Path, ref_text: str):
        key = (str(ref_audio), ref_audio.stat().st_mtime if ref_audio.exists() else 0, ref_text.strip())
        if key not in self._prompts:
            text = ref_text.strip()
            if len(self._prompts) > 16:
                self._prompts.clear()
            self._prompts[key] = self.model.build_prompt_cache(
                prompt_text=text or None, prompt_wav_path=str(ref_audio) if text else None,
                reference_wav_path=str(ref_audio))
        return self._prompts[key]

    def synthesize(self, text: str, ref_audio: Path, ref_text: str, speed: float, seed: int) -> np.ndarray:
        gen = self.model._generate_with_prompt_cache(
            target_text=" ".join(text.split()), prompt_cache=self._prompt(ref_audio, ref_text), min_len=2, max_len=4096,
            inference_timesteps=self.steps, cfg_value=2.0, retry_badcase=True, retry_badcase_max_times=3,
            retry_badcase_ratio_threshold=6.0, streaming=False, seed=seed)
        wav, _, _ = self._next(gen)
        y = wav.squeeze(0).float().cpu().numpy().astype(np.float32)
        if not np.isfinite(y).all():
            raise EngineError("UNKNOWN", "VoxCPM2 trả audio lỗi (NaN)")
        return audio_io.time_stretch(y, self.sample_rate, speed)
