"""Đăng ký các model vào ModelManager (load lười — chỉ nạp khi job cần) và chọn model theo nhóm việc.

Mỗi model trong manifest có khóa "<nhóm việc>:<id>". Nhiều model cùng nhóm việc (vd. Whisper small / large-v3-turbo /
PhoWhisper): các hàm *_key chọn model tốt nhất đã cài (models.best_model, Settings có thể chọn cố định); chưa cài model
nào thì trả khóa của model mặc định cũ để lỗi MODEL_MISSING vẫn chỉ đúng model cần tải.

Test thay model thật bằng model giả bằng cách gọi lại state.models.register(key, loader, group)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..core.errors import EngineError
from .models import best_model

if TYPE_CHECKING:
    from ..core.state import EngineState

TTS_KEY = "tts"
CONTENTVEC_KEY = "rvc:contentvec"
RMVPE_KEY = "rvc:rmvpe"
PRETRAINED_ID = "rvc-pretrained-v2-40k"
ASR_DEFAULT = "whisper-small"
DEMUCS_ID = "demucs-htdemucs"
SPEAKER_ID = "wavlm-base-plus-sv"
PYANNOTE_ID = "pyannote-community-1"
ISOLATOR_ID = "voice-isolator"
SEEDVC_ID = "seed-vc"

ASR_KEY = f"asr:{ASR_DEFAULT}"
SEP_KEY = f"sep:{DEMUCS_ID}"
SPK_KEY = "spk:embed"  # vector giọng (WavLM-SV hoặc log-mel) + gom cụm của engine
DIAR_KEY = f"spk:{PYANNOTE_ID}"  # pipeline pyannote trọn gói
DENOISE_KEY = f"denoise:{ISOLATOR_ID}"
VC_KEY = f"vc:{SEEDVC_ID}"

# Nhóm của ModelManager (nhóm khác nhau loại trừ nhau trên GPU, xem core/model_manager.py)
_GROUP = {"asr": "asr", "sep": "sep", "spk": "asr", "denoise": "sep", "vc": "vc"}


def _preferred(state: "EngineState", task: str) -> str | None:
    return (getattr(state.settings, "preferred", None) or {}).get(task)


def best(state: "EngineState", task: str, lang: str | None = None, need: str | None = None) -> str | None:
    cat = state.catalog
    return best_model(cat.models, cat.installed, task, lang, need, _preferred(state, task))


def asr_key(state: "EngineState", lang: str | None = None) -> str:
    """Whisper cho ngôn ngữ này (PhoWhisper chỉ khi biết chắc là tiếng Việt)."""
    mid = best(state, "asr", lang) or (best(state, "asr") if lang else None) or ASR_DEFAULT
    return f"asr:{mid}"


def sep_model(state: "EngineState") -> str:
    return best(state, "sep") or DEMUCS_ID


def sep_key(state: "EngineState") -> str:
    return f"sep:{sep_model(state)}"


def diarizer_key(state: "EngineState") -> str:
    """DIAR_KEY nếu dùng pyannote, không thì SPK_KEY (vector giọng WavLM-SV / log-mel + gom cụm của engine)."""
    return DIAR_KEY if best(state, "spk") == PYANNOTE_ID else SPK_KEY


def denoise_key(state: "EngineState") -> str | None:
    """None = chưa cài model khử nhiễu → dùng khử nhiễu phổ (noisereduce) như trước."""
    mid = best(state, "denoise")
    return f"denoise:{mid}" if mid else None


def tts_key(state: "EngineState", model_id: str) -> str:
    """Model TTS mặc định (settings.tts_model) dùng khóa "tts"; model khác "tts:<id>" (cùng nhóm, gỡ theo LRU)."""
    return TTS_KEY if model_id == state.settings.tts_model else f"{TTS_KEY}:{model_id}"


def pick_tts_model(state: "EngineState", lang: str, need: str | None = None) -> str:
    """Model TTS tốt nhất đã cài đọc được ngôn ngữ này (need="edit": chỉ model sửa lời được — F5-TTS).
    Chưa cài model nào phù hợp → model mặc định (settings.tts_model) để lỗi thiếu model chỉ đúng model cần tải."""
    return best(state, "tts", lang, need) or state.settings.tts_model


def rvc_voice_key(voice_id: str) -> str:
    return f"rvc:voice:{voice_id}"


def register_default_models(state: "EngineState") -> None:
    cat = state.catalog

    def load_tts_model(model_id: str, device: str):
        m = cat.require(model_id)
        if m.arch == "VieNeuV3Turbo":
            from .tts.vieneu_backend import VieNeuBackend

            return VieNeuBackend(cat.dir(m.id), device)
        if m.arch == "VoxCPM2":
            from .tts.voxcpm_backend import VoxCPMBackend

            return VoxCPMBackend(cat.dir(m.id), device)
        from .tts.f5_wrapper import F5Backend, ema_safetensors

        voc = cat.require("vocos-mel-24khz")
        vocab = next((state.paths.models / f.path for f in m.files if f.path.endswith("vocab.txt")), None)
        ckpt = next(state.paths.models / f.path for f in m.files if not f.path.endswith("vocab.txt"))
        if ckpt.suffix == ".pt":
            ckpt = ema_safetensors(ckpt)
        return F5Backend(device, ckpt, vocab, m.arch or "F5TTS_v1_Base", cat.dir(voc.id), lowercase=m.lowercase)

    state.models.register(TTS_KEY, lambda device: load_tts_model(state.settings.tts_model, device), "tts")
    for m in cat.models.values():
        if m.task == "tts" and m.id != state.settings.tts_model:
            state.models.register(f"{TTS_KEY}:{m.id}", lambda device, mid=m.id: load_tts_model(mid, device), "tts")

    def load_contentvec(device: str):
        from .rvc.infer import ContentEncoder

        cat.require("contentvec")
        return ContentEncoder(cat.dir("contentvec"), device, state.half())

    def load_rmvpe(device: str):
        from .rvc.infer import F0Extractor

        cat.require("rmvpe")
        return F0Extractor(cat.path("rmvpe"), device, state.half())

    state.models.register(CONTENTVEC_KEY, load_contentvec, "rvc")
    state.models.register(RMVPE_KEY, load_rmvpe, "rvc")

    def load_asr(model_id: str, device: str):
        from .preprocess.asr import Whisper

        m = cat.require(model_id)
        only = m.languages[0] if m.languages and len(m.languages) == 1 else None
        return Whisper(cat.dir(model_id), device, force_language=only)

    def load_separator(model_id: str, device: str):
        cat.require(model_id)
        if model_id == DEMUCS_ID:
            from .preprocess.separate import Separator

            return Separator(cat.dir(model_id), device)
        from .preprocess.roformer import RoformerSeparator

        return RoformerSeparator(cat.path(model_id), device)

    def load_denoiser(model_id: str, device: str):
        from .preprocess.isolate import VoiceIsolator

        cat.require(model_id)
        return VoiceIsolator(cat.path(model_id), device)

    def load_vc(model_id: str, device: str):
        from .vc.seedvc import SeedVC

        cat.require(model_id)
        return SeedVC(cat.dir(model_id), device)

    def load_pyannote(device: str):
        from .edit.diarize import PyannoteDiarizer

        cat.require(PYANNOTE_ID)
        return PyannoteDiarizer(cat.dir(PYANNOTE_ID), device)

    loaders = {"asr": load_asr, "sep": load_separator, "denoise": load_denoiser, "vc": load_vc}
    for m in cat.models.values():
        if m.task in loaders:
            state.models.register(f"{m.task}:{m.id}", lambda device, mid=m.id, t=m.task: loaders[t](mid, device),
                                  _GROUP[m.task])
    if PYANNOTE_ID in cat.models:
        state.models.register(DIAR_KEY, load_pyannote, "asr")

    def load_speaker(device: str):
        from .edit.diarize import MelStatsEmbedder, WavLMEmbedder

        # Chưa tải model nhận diện giọng: vẫn chạy được bằng đặc trưng log-mel (kém chính xác hơn)
        if SPEAKER_ID in cat.models and cat.installed(SPEAKER_ID):
            return WavLMEmbedder(cat.dir(SPEAKER_ID), device)
        return MelStatsEmbedder()

    state.models.register(SPK_KEY, load_speaker, "asr")


def ensure_rvc_voice(state: "EngineState", voice_id: str):
    """Nạp synthesizer RVC của một giọng (qua ModelManager)."""
    key = rvc_voice_key(voice_id)
    if not state.models.is_registered(key):
        profile = state.voices.get(voice_id)
        if not profile.rvc_model:
            raise EngineError("NO_STS_VOICE")
        d = state.voices.dir(voice_id)

        def load(device: str):
            from .rvc.infer import RvcModel

            return RvcModel.from_files(d / profile.rvc_model, d / "rvc.json", device, state.half())

        state.models.register(key, load, "rvc")
    return state.models.get(key)


def ensure_train_nets(state: "EngineState", voice_id: str) -> None:
    """Đăng ký bộ mạng huấn luyện (generator + discriminator từ pretrained) của một giọng vào ModelManager."""
    key = f"train:{voice_id}"
    if state.models.is_registered(key):
        return

    def load(device: str):
        from .rvc.train.config import CONFIG_40K
        from .rvc.train.trainer import build_nets, load_pretrained

        cat = state.catalog
        cat.require(PRETRAINED_ID)
        nets = build_nets(CONFIG_40K, device)
        load_pretrained(nets, cat.path(PRETRAINED_ID, 0), cat.path(PRETRAINED_ID, 1))
        return nets

    state.models.register(key, load, "train")
