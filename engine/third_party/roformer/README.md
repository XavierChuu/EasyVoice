# third_party/roformer — Mel-Band RoFormer (vendored)

Kiến trúc Mel-Band RoFormer (chỉ dùng để suy luận) cho model tách vocal `melband-roformer-vocals`
(checkpoint `MelBandRoformer.ckpt` của Kimberley Jensen, MIT). Phần chia chunk / ghép là code của app:
`easyvoice_engine/services/preprocess/roformer.py`.

| | |
|---|---|
| Nguồn gốc | [ZFTurbo/Music-Source-Separation-Training](https://github.com/ZFTurbo/Music-Source-Separation-Training) `models/bs_roformer/{mel_band_roformer,attend}.py` (dựa trên lucidrains/BS-RoFormer, MIT) |
| Commit gốc | `1523206d12a521bdb20673726562524cf0f9635b` |
| Cấu hình dùng | `configs/KimberleyJensen/config_vocals_mel_band_roformer_kj.yaml` (chép thành `KJ_CONFIG` trong `roformer.py`) |
| License | MIT — xem `LICENSE.msst` |

## Thay đổi so với bản gốc
- `mel_band_roformer.py`: `from models.bs_roformer.attend import Attend` → `from .attend import Attend`;
  bỏ phụ thuộc `beartype` (thay bằng decorator rỗng, `typing` thay cho `beartype.typing`).
- Không sửa logic tính toán.
