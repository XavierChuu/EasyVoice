# third_party/voxcpm — VoxCPM2 (vendored, chỉ suy luận)

Model TTS `voxcpm2` (OpenBMB, 2B tham số, 30 ngôn ngữ, 48 kHz). Phần nạp model / chọn chế độ clone giọng là code
của app: `easyvoice_engine/services/tts/voxcpm_backend.py`.

| | |
|---|---|
| Nguồn gốc | [OpenBMB/VoxCPM](https://github.com/OpenBMB/VoxCPM) `src/voxcpm/model/{voxcpm2,utils}.py`, `src/voxcpm/modules/` |
| Commit gốc | `300e4260b509066151d623dc9c0aa922cf82232b` |
| License | Apache-2.0 — xem `LICENSE` |

## Thay đổi so với bản gốc
- Chỉ lấy phần suy luận của VoxCPM2: bỏ `core.py`, `cli.py`, `zipenhancer.py`, `training/`, `timestamps/`, `utils/`
  và `model/voxcpm.py` (VoxCPM 1) — các phần này kéo theo funasr, modelscope, gradio, wetext.
- `__init__.py` gốc import `core` → để trống; `model/__init__.py` chỉ xuất `VoxCPM2Model`.
- Không sửa logic tính toán. (Bản gốc đã nạp `audiovae.pth` bằng `torch.load(weights_only=True)`.)
