# third_party/seed_vc — Seed-VC v1 (vendored, chỉ suy luận)

Đổi giọng không cần train (model `seed-vc`, bản giọng nói `whisper_small_wavenet`, 22,05 kHz). Vòng suy luận
(chia đoạn, ghép crossfade) và việc nạp model là code của app: `easyvoice_engine/services/vc/seedvc.py`.

| | |
|---|---|
| Nguồn gốc | [Plachtaa/seed-vc](https://github.com/Plachtaa/seed-vc) `modules/` (phần cần cho suy luận v1) |
| Commit gốc | `51383efd921027683c89e5348211d93ff12ac2a8` |
| License | GPL-3.0 — xem `LICENSE` (tương thích với GPL-3.0-or-later của Evoice) |
| Thành phần bên trong | `modules/bigvgan/` từ NVIDIA BigVGAN (MIT, dựa trên HiFi-GAN MIT); `modules/campplus/` CAM++ từ 3D-Speaker / FunASR (Apache-2.0) |
| Cấu hình | `configs/whisper_small_wavenet.json` = `preprocess_params` + `model_params` của `configs/presets/config_dit_mel_seed_uvit_whisper_small_wavenet.yml` (chuyển sang JSON để không cần PyYAML) |

## Thay đổi so với bản gốc
- Chỉ lấy `commons, diffusion_transformer, flow_matching, length_regulator, wavenet, encodec, audio`,
  `campplus/`, `bigvgan/` (bỏ thư mục `cuda` của BigVGAN — kernel CUDA tự build). Không lấy v2, openvoice, hifigan, rmvpe.
- `from modules.` → `from seed_vc.modules.` (tránh trùng tên gói `modules`).
- `commons.py`: thay gói `munch` bằng lớp `Munch(dict)` nhỏ cùng hành vi truy cập thuộc tính.
- `length_regulator.py`: `from dac.nn.quantize import VectorQuantize` chuyển vào nhánh `is_discrete`
  (cấu hình dùng `is_discrete: false`, không cần gói descript-audio-codec).
- `bigvgan/utils.py`: `matplotlib` chỉ import trong hàm vẽ phổ.
- Không sửa logic tính toán. Checkpoint được nạp bằng `torch.load(weights_only=True)` → safetensors ở phía app
  (bản gốc dùng `torch.load` không giới hạn).
