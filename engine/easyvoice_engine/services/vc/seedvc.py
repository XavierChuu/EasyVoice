"""Đổi giọng không cần train: Seed-VC v1 (Plachta, GPL-3.0), bản giọng nói whisper_small_wavenet, 22,05 kHz.

Mã suy luận vendored ở engine/third_party/seed_vc. Thành phần (đều nạp từ thư mục model local, mọi checkpoint pickle
chuyển sang safetensors bằng weights_only):
- dit.pth: DiT + length regulator (flow matching trên mel)
- whisper-small/: encoder Whisper (đặc trưng nội dung lời nói)
- campplus.bin: CAM++ (vector âm sắc của giọng đích)
- bigvgan/: vocoder BigVGAN v2 22 kHz

convert(audio, sr, ref) → giọng của ref đọc nội dung của audio. Âm thanh dài được chia đoạn (cửa sổ ngữ cảnh 30 s
gồm cả ref) và ghép crossfade như inference.py gốc."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import numpy as np

from ...core.errors import EngineError
from .. import audio_io

SR = 22050
HOP = 256
REF_MAX_SEC = 25
OVERLAP_FRAMES = 16


class SeedVC:
    sample_rate = SR

    def __init__(self, model_dir: Path | None, device: str, weights: bool = True) -> None:
        """model_dir=None / weights=False: trọng số ngẫu nhiên, encoder Whisper cấu hình nhỏ (test)."""
        import os

        import torch

        os.environ.setdefault("TQDM_DISABLE", "1")  # thanh tiến độ từng bước diffusion → không ghi vào log engine

        from ..rvc import THIRD_PARTY  # noqa: F401 — đưa engine/third_party vào sys.path
        from seed_vc.modules.audio import mel_spectrogram
        from seed_vc.modules.bigvgan import bigvgan
        from seed_vc.modules.campplus.DTDNN import CAMPPlus
        from seed_vc.modules.commons import build_model, recursive_munch

        from ..weights import load_state, unflatten

        cfg = json.loads((THIRD_PARTY / "seed_vc" / "configs" / "whisper_small_wavenet.json").read_text(encoding="utf-8"))
        params = recursive_munch(cfg["model_params"])
        params.dit_type = "DiT"
        self.device = torch.device(device)
        model = build_model(params, stage="DiT")
        if weights:
            for p in (model_dir / "dit.pth", model_dir / "campplus.bin", model_dir / "bigvgan" / "bigvgan_generator.pt",
                      model_dir / "whisper-small" / "model.safetensors"):
                if not p.exists():
                    raise EngineError("MODEL_MISSING", str(p))
            state = unflatten(load_state(model_dir / "dit.pth", lambda o: o["net"]), 1)
            for key in model:
                own = model[key].state_dict()
                sd = {k.removeprefix("module."): v for k, v in state.get(key, {}).items()}
                model[key].load_state_dict({k: v for k, v in sd.items() if k in own and v.shape == own[k].shape},
                                           strict=False)
        for key in model:
            model[key].eval().to(self.device)
        model.cfm.estimator.setup_caches(max_batch_size=1, max_seq_length=8192)
        self.model = model

        self.campplus = CAMPPlus(feat_dim=80, embedding_size=192)
        if weights:
            self.campplus.load_state_dict(load_state(model_dir / "campplus.bin"))
        self.campplus.eval().to(self.device)

        if weights:
            h = bigvgan.load_hparams_from_json(str(model_dir / "bigvgan" / "config.json"))
        else:
            h = bigvgan.AttrDict(dict(
                resblock="1", upsample_rates=[4, 4, 2, 2, 2, 2], upsample_kernel_sizes=[8, 8, 4, 4, 4, 4],
                upsample_initial_channel=128, resblock_kernel_sizes=[3], resblock_dilation_sizes=[[1, 3, 5]],
                use_tanh_at_final=False, use_bias_at_final=False, activation="snakebeta", snake_logscale=True,
                num_mels=80, sampling_rate=SR))
        voc = bigvgan.BigVGAN(h, use_cuda_kernel=False)
        if weights:
            voc.load_state_dict(load_state(model_dir / "bigvgan" / "bigvgan_generator.pt", lambda o: o["generator"]))
        voc.remove_weight_norm()
        self.vocoder = voc.eval().to(self.device)

        from transformers import WhisperConfig, WhisperFeatureExtractor, WhisperModel

        half = self.device.type == "cuda"
        if weights:
            wdir = model_dir / "whisper-small"
            whisper = WhisperModel.from_pretrained(str(wdir), torch_dtype=torch.float16 if half else torch.float32)
            self.feat = WhisperFeatureExtractor.from_pretrained(str(wdir))
        else:
            whisper = WhisperModel(WhisperConfig(d_model=768, encoder_layers=1, decoder_layers=1, encoder_attention_heads=4,
                                                 decoder_attention_heads=4, encoder_ffn_dim=64, decoder_ffn_dim=64))
            self.feat = WhisperFeatureExtractor()
        del whisper.decoder
        self.whisper = whisper.to(self.device).eval()
        self.mel_args = dict(n_fft=1024, win_size=1024, hop_size=HOP, num_mels=80, sampling_rate=SR, fmin=0, fmax=None,
                             center=False)
        self._mel = mel_spectrogram
        self._torch = torch
        self._amp = half

    # ------------------------------------------------------------------ đặc trưng
    def _semantic(self, w16):
        torch = self._torch
        inputs = self.feat([w16.squeeze(0).cpu().numpy()], return_tensors="pt", return_attention_mask=True,
                           sampling_rate=16000)
        feats = self.whisper._mask_input_features(inputs.input_features, attention_mask=inputs.attention_mask)
        with torch.no_grad():
            out = self.whisper.encoder(feats.to(self.device, self.whisper.encoder.dtype), return_dict=True)
        return out.last_hidden_state.to(torch.float32)[:, : w16.size(-1) // 320 + 1]

    def _semantic_long(self, w16):
        """Encoder Whisper nhận tối đa 30 s → chia đoạn chồng 5 s (như inference.py)."""
        torch = self._torch
        if w16.size(-1) <= 16000 * 30:
            return self._semantic(w16)
        overlap, parts, buffer, pos = 5, [], None, 0
        while pos < w16.size(-1):
            if buffer is None:
                chunk = w16[:, pos: pos + 16000 * 30]
            else:
                chunk = torch.cat([buffer, w16[:, pos: pos + 16000 * (30 - overlap)]], dim=-1)
            s = self._semantic(chunk)
            parts.append(s if pos == 0 else s[:, 50 * overlap:])
            buffer = chunk[:, -16000 * overlap:]
            pos += 30 * 16000 if pos == 0 else chunk.size(-1) - 16000 * overlap
        return torch.cat(parts, dim=1)

    # ------------------------------------------------------------------ đổi giọng
    def convert(self, audio: np.ndarray, sr: int, ref: np.ndarray, ref_sr: int, steps: int = 25,
                cfg_rate: float = 0.7, on_progress: Callable[[float], None] | None = None) -> np.ndarray:
        """Trả audio 22,05 kHz: nội dung của audio, giọng của ref."""
        torch = self._torch
        import torchaudio

        src = torch.from_numpy(audio_io.resample(np.asarray(audio, np.float32), sr, SR))[None].to(self.device)
        ref_t = torch.from_numpy(audio_io.resample(np.asarray(ref, np.float32), ref_sr, SR)[: SR * REF_MAX_SEC])[None]
        ref_t = ref_t.to(self.device)
        with torch.no_grad():
            src16 = torchaudio.functional.resample(src, SR, 16000)
            ref16 = torchaudio.functional.resample(ref_t, SR, 16000)
            s_alt = self._semantic_long(src16)
            s_ori = self._semantic(ref16)
            mel = self._mel(src.float(), **self.mel_args)
            mel2 = self._mel(ref_t.float(), **self.mel_args)
            fb = torchaudio.compliance.kaldi.fbank(ref16, num_mel_bins=80, dither=0, sample_frequency=16000)
            style = self.campplus((fb - fb.mean(dim=0, keepdim=True)).unsqueeze(0))
            cond = self.model.length_regulator(s_alt, ylens=torch.LongTensor([mel.size(2)]).to(self.device),
                                               n_quantizers=3, f0=None)[0]
            prompt = self.model.length_regulator(s_ori, ylens=torch.LongTensor([mel2.size(2)]).to(self.device),
                                                 n_quantizers=3, f0=None)[0]
            window = SR // HOP * 30 - mel2.size(2)
            if window <= OVERLAP_FRAMES * 2:
                raise EngineError("BAD_REQUEST", "giọng mẫu quá dài")
            overlap = OVERLAP_FRAMES * HOP
            done, chunks, prev = 0, [], None
            total = cond.size(1)
            while done < total:
                part = cond[:, done: done + window]
                last = done + window >= total
                cat = torch.cat([prompt, part], dim=1)
                with torch.autocast(device_type=self.device.type, dtype=torch.float16, enabled=self._amp):
                    out = self.model.cfm.inference(cat, torch.LongTensor([cat.size(1)]).to(self.device), mel2, style,
                                                   None, steps, inference_cfg_rate=cfg_rate)[:, :, mel2.size(-1):]
                wave = self.vocoder(out.float()).squeeze().float().cpu().numpy().reshape(-1)
                if prev is None:
                    if last:
                        chunks.append(wave)
                        break
                    chunks.append(wave[:-overlap])
                else:
                    head = _crossfade(prev, wave, overlap)
                    chunks.append(head if last else head[:-overlap])
                    if last:
                        break
                prev = wave[-overlap:]
                done += out.size(2) - OVERLAP_FRAMES
                if on_progress:
                    on_progress(min(1.0, done / total))
        y = np.concatenate(chunks).astype(np.float32)
        if on_progress:
            on_progress(1.0)
        return np.clip(y, -1.0, 1.0)


def _crossfade(prev: np.ndarray, cur: np.ndarray, n: int) -> np.ndarray:
    cur = cur.copy()
    k = min(n, len(cur), len(prev))
    fade_in = np.cos(np.linspace(np.pi / 2, 0, n)) ** 2
    fade_out = np.cos(np.linspace(0, np.pi / 2, n)) ** 2
    cur[:k] = cur[:k] * fade_in[:k] + prev[-n:][:k] * fade_out[:k]
    return cur
