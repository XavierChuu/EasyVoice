"""Checkpoint dạng pickle (.pth / .pt / .ckpt / .bin) → safetensors, chuyển một lần cạnh file gốc.

torch.load(weights_only=True) chỉ dựng lại tensor / kiểu cơ bản, không chạy mã pickle tùy ý (cùng chính sách với
services/rvc/import_pth.py). Lần nạp sau đọc thẳng safetensors: nhanh hơn và không cần đụng tới pickle nữa."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from ..core.errors import EngineError

log = logging.getLogger(__name__)


def flatten(obj, prefix: str = "") -> dict:
    """dict lồng nhau của tensor → {"a.b.c": tensor} (bỏ phần không phải tensor: số bước, cấu hình…)."""
    import torch

    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(flatten(v, f"{prefix}{k}."))
    elif isinstance(obj, torch.Tensor):
        out[prefix[:-1]] = obj
    return out


def unflatten(flat: dict, depth: int) -> dict:
    """Ngược với flatten cho depth tầng đầu: {"net.cfm.w": t}, depth=1 → {"net": {"cfm.w": t}}."""
    out: dict = {}
    for k, v in flat.items():
        parts = k.split(".", depth)
        d = out
        for p in parts[:-1]:
            d = d.setdefault(p, {})
        d[parts[-1]] = v
    return out


def safetensors_of(src: Path, pick: Callable[[object], object] | None = None) -> Path:
    """Đường dẫn bản safetensors của checkpoint src (tạo nếu chưa có / file gốc mới hơn). pick: chọn phần cần giữ
    (vd. obj["state_dict"]); mặc định giữ mọi tensor, khóa nối bằng dấu chấm."""
    out = src.with_suffix(src.suffix + ".safetensors")
    if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    import torch
    from safetensors.torch import save_file

    log.info("chuyển %s → %s", src.name, out.name)
    try:
        obj = torch.load(str(src), map_location="cpu", weights_only=True)
    except Exception as exc:  # noqa: BLE001 — pickle có đối tượng lạ → từ chối thay vì chạy mã
        raise EngineError("BAD_FILE", f"{src.name}: không đọc được an toàn ({exc})") from exc
    tensors = flatten(pick(obj) if pick else obj)
    if not tensors:
        raise EngineError("BAD_FILE", f"{src.name}: không có trọng số")
    tmp = out.with_suffix(".tmp")
    save_file({k: v.detach().clone().contiguous() for k, v in tensors.items()}, str(tmp))  # clone: bỏ tensor dùng chung bộ nhớ
    tmp.replace(out)
    return out


def load_state(src: Path, pick: Callable[[object], object] | None = None, device: str = "cpu") -> dict:
    from safetensors.torch import load_file

    return load_file(str(safetensors_of(src, pick)), device=device)
