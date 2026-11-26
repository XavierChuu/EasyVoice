from types import SimpleNamespace

from easyvoice_engine.services.models import ManifestModel, ModelCatalog, best_model
from easyvoice_engine.services.registry import (ASR_KEY, DIAR_KEY, SEP_KEY, SPK_KEY, TTS_KEY, asr_key, diarizer_key,
                                                 pick_tts_model, sep_key, tts_key)
from easyvoice_engine.services.tts.pipeline import text_language


def _m(mid, task, priority=0, languages=None, caps=()):
    return ManifestModel(id=mid, name=mid, role="x", group="tts", license="x", task=task, priority=priority,
                         languages=languages, capabilities=list(caps), files=[])


def _state(installed: set[str], default="base", preferred=None):
    models = {
        "base": _m("base", "tts", {"en": 20, "zh": 20, "*": 5}, ["en", "zh"], ["edit"]),
        "vi": _m("vi", "tts", {"vi": 10}, ["vi"], ["edit"]),
        "vieneu": _m("vieneu", "tts", {"vi": 30, "en": 10}, ["vi", "en"]),
        "vox": _m("vox", "tts", {"vi": 20, "*": 30}, ["vi", "en", "ja"]),
        "whisper-small": _m("whisper-small", "asr", 10),
        "turbo": _m("turbo", "asr", 20),
        "pho": _m("pho", "asr", 30, ["vi"]),
        "demucs-htdemucs": _m("demucs-htdemucs", "sep", 10),
        "roformer": _m("roformer", "sep", 20),
        "wavlm-base-plus-sv": _m("wavlm-base-plus-sv", "spk", 20),
        "pyannote-community-1": _m("pyannote-community-1", "spk", 30),
    }
    cat = SimpleNamespace(models=models, installed=lambda mid: mid in installed)
    return SimpleNamespace(catalog=cat, settings=SimpleNamespace(tts_model=default, preferred=preferred or {}))


def test_text_language():
    assert text_language("Xin chào các bạn", "en") == "vi"
    assert text_language("Hello there", "vi") == "vi"  # không có dấu → theo ngôn ngữ giọng mẫu
    assert text_language("Hello there", "en") == "en"
    assert text_language("Hello", "unknown") == "en"


def test_pick_vi_model_when_installed():
    st = _state({"base", "vi"})
    assert pick_tts_model(st, "vi") == "vi"
    assert pick_tts_model(st, "en") == "base"
    assert tts_key(st, "base") == TTS_KEY and tts_key(st, "vi") == "tts:vi"


def test_fallback_to_default_when_vi_missing():
    assert pick_tts_model(_state({"base"}), "vi") == "base"  # base đọc tạm tiếng Việt ("*": 5)
    assert pick_tts_model(_state(set()), "vi") == "base"  # chưa cài gì: model mặc định → lỗi thiếu model đúng model


def test_best_tts_by_language_priority_and_capability():
    st = _state({"base", "vi", "vieneu", "vox"})
    assert pick_tts_model(st, "vi") == "vieneu"
    assert pick_tts_model(st, "en") == "vox"
    assert pick_tts_model(st, "ja") == "vox"
    assert pick_tts_model(st, "vi", need="edit") == "vi"  # sửa lời: chỉ F5-TTS
    assert pick_tts_model(st, "en", need="edit") == "base"


def test_preferred_model_wins_only_when_usable():
    st = _state({"base", "vi", "vieneu", "vox"}, preferred={"tts": "vox"})
    assert pick_tts_model(st, "vi") == "vox"
    st = _state({"base", "vieneu"}, preferred={"tts": "vieneu"})
    assert pick_tts_model(st, "ja") == "base"  # model chọn không đọc được tiếng Nhật → tự chọn
    st = _state({"base", "vi"}, preferred={"tts": "vox"})  # model chọn chưa cài
    assert pick_tts_model(st, "vi") == "vi"


def test_asr_sep_spk_selection():
    st = _state({"whisper-small", "turbo", "pho", "roformer", "demucs-htdemucs", "pyannote-community-1"})
    assert asr_key(st, "vi") == "asr:pho"
    assert asr_key(st, "en") == "asr:turbo"
    assert asr_key(st, None) == "asr:turbo"  # tự nhận diện ngôn ngữ: không dùng model chỉ đọc tiếng Việt
    assert sep_key(st) == "sep:roformer"
    assert diarizer_key(st) == DIAR_KEY
    st = _state(set())
    assert asr_key(st, "vi") == ASR_KEY and sep_key(st) == SEP_KEY and diarizer_key(st) == SPK_KEY
    st = _state({"pyannote-community-1", "wavlm-base-plus-sv"}, preferred={"spk": "wavlm-base-plus-sv"})
    assert diarizer_key(st) == SPK_KEY


def test_manifest_tasks_are_consistent():
    cat = ModelCatalog(__import__("pathlib").Path("does-not-exist"))
    tasks = {m.task for m in cat.models.values()}
    assert {"tts", "asr", "sep", "spk", "denoise", "vc"} <= tasks
    for m in cat.models.values():
        if m.task == "tts":
            assert m.languages, m.id  # TTS phải khai ngôn ngữ để chọn theo văn bản
    assert best_model(cat.models, lambda mid: False, "asr") is None
