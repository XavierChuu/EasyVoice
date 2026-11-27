# third_party/vieneu + vieneu_utils — SDK VieNeu-TTS (vendored)

SDK Python của VieNeu-TTS, dùng cho model `vieneu-v3-turbo` (TTS tiếng Việt + Anh, 48 kHz). Phần nạp model từ
thư mục local / chọn GPU-CPU là code của app: `easyvoice_engine/services/tts/vieneu_backend.py`.

| | |
|---|---|
| Nguồn gốc | gói PyPI `vieneu==3.8.5` ([pnnbao97/VieNeu-TTS](https://github.com/pnnbao97/VieNeu-TTS)), thư mục `vieneu/` và `vieneu_utils/` |
| License | Apache-2.0 — xem `LICENSE` |

## Vì sao vendored
Gói PyPI khai `gradio` là phụ thuộc bắt buộc (chỉ dùng cho Web UI) và còn cài thêm hai gói cấp cao nhất tên `apps`
và `examples` vào site-packages. Đường suy luận v3 Turbo chỉ cần `sea-g2p`, `kaldi-native-fbank`, `onnxruntime`,
`tokenizers`, `huggingface_hub`, `librosa`, `soxr` — khai trong `engine/pyproject.toml`.

## Thay đổi so với bản gốc
- Bỏ `assets/samples/` (audio mẫu), `assets/voices.json`, `assets/voices_v3_nano.json` (giọng có sẵn của bản cũ / Nano).
- Không sửa mã nguồn. App luôn đặt `HF_HUB_OFFLINE=1` nên các lệnh gọi Hub của SDK (đếm lượt tải) không chạy ra mạng;
  đường dẫn codec ONNX được truyền vào qua `functools.partial` trong `vieneu_backend.py`.
