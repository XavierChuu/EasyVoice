"""Gói xuất sang phần mềm dựng (Premiere Pro / After Effects / DaVinci / Final Cut): một thư mục gồm
- bản mix + một stem cho mỗi track phát ra tiếng, WAV 48 kHz / 24-bit, cùng độ dài, bắt đầu từ 0 (thả vào timeline là khớp
  đến từng mẫu, không lệch như khi cắt theo khung hình);
- <tên>_Premiere.xml: Final Cut Pro 7 XML (xmeml v4) — Premiere / DaVinci Resolve nhập thành sequence sẵn các track stem;
- <tên>_AfterEffects.jsx: script tạo composition, đặt stem thành layer, phụ đề thành text layer + marker;
- <tên>.srt (nếu đã chép lời) và HUONG_DAN.txt.
Bản mix chuẩn hóa loudness thì stem nhân cùng hệ số, nên cộng các stem lại vẫn ra đúng bản mix (trừ phần limiter chặn đỉnh)."""

from __future__ import annotations

import json
import math
import re
import shutil
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

import numpy as np

from ...core.errors import EngineError
from .. import audio_io
from . import dsp

# Khung hình / giây cho phép → (timebase, ntsc) của xmeml. 23.976 / 29.97 / 59.94 là chuẩn NTSC (timebase * 1000/1001).
FPS: dict[str, tuple[int, bool]] = {
    "23.976": (24, True), "24": (24, False), "25": (25, False), "29.97": (30, True), "30": (30, False),
    "50": (50, False), "59.94": (60, True), "60": (60, False),
}


@dataclass
class Stem:
    name: str  # tên track (hiển thị)
    file: str  # đường dẫn tương đối trong gói
    audio: np.ndarray


def fps_value(fps: str) -> float:
    base, ntsc = FPS[fps]
    return base * 1000 / 1001 if ntsc else float(base)


def ascii_name(name: str, fallback: str = "track") -> str:
    """Tên file an toàn cho mọi máy / phần mềm dựng: bỏ dấu tiếng Việt, chỉ giữ chữ-số-gạch."""
    s = unicodedata.normalize("NFKD", name.replace("đ", "d").replace("Đ", "D"))
    s = re.sub(r"[^A-Za-z0-9]+", "_", s.encode("ascii", "ignore").decode()).strip("_")
    return s[:60] or fallback


def unique_dir(parent: Path, name: str) -> Path:
    d, i = parent / name, 2
    while d.exists():
        d, i = parent / f"{name} ({i})", i + 1
    d.mkdir(parents=True)
    return d


def file_url(path: Path) -> str:
    """file:///Users/a/b.wav · file:///C:/Users/a/b.wav (dạng Premiere / Resolve đọc được)."""
    p = path.resolve().as_posix()
    return "file://" + ("" if p.startswith("/") else "/") + quote(p, safe="/:")


# ---------------------------------------------------------------- Final Cut Pro 7 XML (Premiere / DaVinci)
def _rate(fps: str) -> str:
    base, ntsc = FPS[fps]
    return f"<rate><timebase>{base}</timebase><ntsc>{'TRUE' if ntsc else 'FALSE'}</ntsc></rate>"


def fcp_xml(name: str, fps: str, width: int, height: int, frames: int, stems: list[tuple[str, Path]], depth: int) -> str:
    """Sequence `name` dài `frames` khung, mỗi stem (tên, file tuyệt đối) một track audio đặt ở 0."""
    rate = _rate(fps)
    tc = (f"<timecode>{rate}<string>00:00:00:00</string><frame>0</frame>"
          f"<displayformat>{'DF' if FPS[fps][1] else 'NDF'}</displayformat></timecode>")
    tracks = []
    for i, (track, path) in enumerate(stems, 1):
        tracks.append(f"""        <track>
          <clipitem id="clipitem-{i}">
            <name>{escape(track)}</name>
            <enabled>TRUE</enabled>
            <duration>{frames}</duration>
            {rate}
            <start>0</start>
            <end>{frames}</end>
            <in>0</in>
            <out>{frames}</out>
            <file id="file-{i}">
              <name>{escape(path.name)}</name>
              <pathurl>{escape(file_url(path))}</pathurl>
              {rate}
              <duration>{frames}</duration>
              {tc}
              <media>
                <audio>
                  <samplecharacteristics><depth>{depth}</depth><samplerate>48000</samplerate></samplecharacteristics>
                  <channelcount>1</channelcount>
                </audio>
              </media>
            </file>
            <sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack>
          </clipitem>
          <enabled>TRUE</enabled>
          <locked>FALSE</locked>
        </track>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmeml>
<xmeml version="4">
  <sequence id="sequence-1">
    <name>{escape(name)}</name>
    <duration>{frames}</duration>
    {rate}
    {tc}
    <media>
      <video>
        <format>
          <samplecharacteristics>
            {rate}
            <width>{width}</width>
            <height>{height}</height>
            <anamorphic>FALSE</anamorphic>
            <pixelaspectratio>square</pixelaspectratio>
            <fielddominance>none</fielddominance>
          </samplecharacteristics>
        </format>
        <track><enabled>TRUE</enabled><locked>FALSE</locked></track>
      </video>
      <audio>
        <numOutputChannels>2</numOutputChannels>
        <format>
          <samplecharacteristics><depth>{depth}</depth><samplerate>48000</samplerate></samplecharacteristics>
        </format>
{chr(10).join(tracks)}
      </audio>
    </media>
  </sequence>
</xmeml>
"""


# ---------------------------------------------------------------- After Effects (ExtendScript, ES3)
AE_TEMPLATE = r"""// Evoice -> After Effects. Mở After Effects, chọn File > Scripts > Run Script File... rồi chọn file này.
// Script nhập bản mix + các stem (cùng thư mục với file này), tạo composition, đặt stem thành layer audio,
// phụ đề thành text layer kèm marker. Có thể Undo (Cmd/Ctrl+Z) một lần để gỡ toàn bộ.
(function () {
    var DATA = __DATA__;
    var here = File($.fileName).parent;
    function need(rel) {
        var f = new File(here.fsName + "/" + rel);
        if (!f.exists) { throw new Error("Thiếu file / Missing file: " + f.fsName); }
        return f;
    }
    app.beginUndoGroup("Evoice: " + DATA.name);
    try {
        if (!app.project) { app.newProject(); }
        var proj = app.project;
        var folder = proj.items.addFolder(DATA.name + " (Evoice)");
        function imp(rel) {
            var item = proj.importFile(new ImportOptions(need(rel)));
            item.parentFolder = folder;
            return item;
        }
        var comp = proj.items.addComp(DATA.name, DATA.width, DATA.height, 1, DATA.duration, DATA.fps);
        comp.parentFolder = folder;
        var i, layer;
        if (DATA.mix) {
            layer = comp.layers.add(imp(DATA.mix));
            layer.name = "MIX (" + DATA.mixLabel + ")";
            layer.audioEnabled = !DATA.stems.length; // có stem thì nghe stem, bật layer này để nghe bản mix
            layer.startTime = 0;
        }
        for (i = DATA.stems.length - 1; i >= 0; i--) { // thêm ngược để track đầu nằm trên cùng
            layer = comp.layers.add(imp(DATA.stems[i].file));
            layer.name = DATA.stems[i].name;
            layer.startTime = 0;
        }
        if (DATA.cues.length) {
            var w = DATA.width, h = DATA.height, size = Math.round(Math.min(w, h) * 0.05);
            for (i = DATA.cues.length - 1; i >= 0; i--) {
                var c = DATA.cues[i];
                layer = comp.layers.addBoxText([Math.round(w * 0.86), size * 3.2], c.text);
                var src = layer.property("ADBE Text Properties").property("ADBE Text Document");
                var doc = src.value;
                doc.fontSize = size;
                doc.fillColor = [1, 1, 1];
                doc.applyFill = true;
                doc.applyStroke = true;
                doc.strokeColor = [0, 0, 0];
                doc.strokeWidth = Math.max(2, Math.round(size / 10));
                doc.strokeOverFill = false;
                doc.justification = ParagraphJustification.CENTER_JUSTIFY;
                // Text layer mới lấy kiểu chữ dùng lần trước trong AE (vd. All Caps): đưa về chữ thường như phụ đề
                try { doc.fontCapsOption = FontCapsOption.FONT_NORMAL_CAPS; } catch (e1) {}
                try { doc.allCaps = false; doc.smallCaps = false; } catch (e2) {}
                src.setValue(doc);
                layer.property("ADBE Transform Group").property("ADBE Position")
                    .setValue([w / 2, h * (h > w ? 0.72 : 0.86)]);
                layer.name = (i + 1) + ". " + c.text.substring(0, 40);
                layer.startTime = 0;
                layer.inPoint = c.s;
                layer.outPoint = c.e;
                comp.markerProperty.setValueAtTime(c.s, new MarkerValue(c.text));
            }
        }
        comp.openInViewer();
    } catch (err) {
        alert("Evoice: " + err.message);
    } finally {
        app.endUndoGroup();
    }
})();
"""


def ae_jsx(name: str, fps: float, width: int, height: int, duration: float, mix: str | None, mix_label: str,
           stems: list[tuple[str, str]], cues: list[tuple[float, float, str]]) -> str:
    data = {"name": name, "fps": round(fps, 5), "width": width, "height": height, "duration": round(duration, 4),
            "mix": mix, "mixLabel": mix_label, "stems": [{"name": n, "file": f} for n, f in stems],
            "cues": [{"s": round(s, 3), "e": round(e, 3), "text": t} for s, e, t in cues]}
    # ensure_ascii: tiếng Việt thành \uXXXX — ExtendScript đọc file không BOM theo bảng mã hệ thống, ASCII thì luôn đúng
    return AE_TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=True))


README = """Evoice → Premiere Pro / After Effects / DaVinci Resolve
=======================================================
{name} · {dur} · {fps} fps · {w}×{h} · WAV 48 kHz / {depth}

{mix_line}
  stems/            một file cho mỗi track, cùng độ dài, bắt đầu từ 00:00:00:00
{srt_line}
  {xml}   sequence dựng sẵn (Final Cut Pro 7 XML)
  {jsx}   script tạo composition cho After Effects

PREMIERE PRO
  1. File > Import… chọn {xml} → Premiere tạo bin + sequence "{name}" có sẵn các track stem.
     (Nếu đã chuyển thư mục này đi chỗ khác: Premiere hỏi Link Media → chọn file trong stems/.)
  2. Phụ đề: File > Import… chọn file .srt → kéo vào sequence (thành caption track), hoặc
     Window > Text > Captions > Import captions from file.
  3. Hoặc đơn giản: kéo các file stems/*.wav vào timeline, đặt đầu clip ở 00:00:00:00.

AFTER EFFECTS
  File > Scripts > Run Script File… chọn {jsx} (giữ nguyên file trong thư mục này).
  Script tạo composition "{name}" ({w}×{h}, {fps} fps): mỗi stem một layer audio, layer MIX (tắt tiếng sẵn),
  mỗi câu phụ đề một text layer + marker. Undo một lần (Cmd/Ctrl+Z) để gỡ.

DAVINCI RESOLVE
  File > Import > Timeline… chọn {xml}.

Ghi chú
  - Stem đã gồm âm lượng track/clip, fade và mọi chỉnh sửa trong Evoice; track tắt tiếng không xuất.
  - Cộng các stem lại (để fader 0 dB) là ra bản mix.{lufs_note}

---------------------------------------------------------------------------------------------
PREMIERE PRO: File > Import… → {xml} (sequence with every stem on its own track, starting at 0).
  Subtitles: import the .srt and drop it on the sequence as a caption track.
AFTER EFFECTS: File > Scripts > Run Script File… → {jsx} (keep it next to these files): builds the comp,
  stems as audio layers, a muted MIX layer, one text layer + marker per subtitle. One Undo removes it all.
DAVINCI RESOLVE: File > Import > Timeline… → {xml}.
Stems include track/clip gain, fades and every edit made in Evoice; muted tracks are left out.
"""


def build_package(t, load, sr: int, out_parent: Path, fps: str, width: int, height: int, target_lufs: float | None,
                  cues: list[tuple[float, float, str]], srt_text: str | None, progress=lambda f, s: None) -> dict:
    """Ghi gói vào thư mục mới trong out_parent. Trả {dir, stems, durationSec, lufs, peakDb, floatStems}."""
    tracks = dsp.audible_tracks(t)
    end = max((c.start + c.duration for c in t.clips if c.track_id in {tr.id for tr in tracks}), default=0.0)
    if end <= 0:
        raise EngineError("BAD_REQUEST", "timeline trống")
    f = fps_value(fps)
    frames = math.ceil(end * f - 1e-6)
    total = math.ceil(frames * sr / f)  # độ dài file = đúng số khung (đầu/cuối clip trong NLE không bị hụt)
    mix = np.zeros(total, dtype=np.float32)
    stems: list[Stem] = []
    used: set[str] = set()
    for i, tr in enumerate(tracks, 1):
        progress(0.05 + 0.5 * i / max(1, len(tracks)), "stems")
        y = dsp.render(t, load, sr, [tr.id], end=end)
        if not np.any(y):
            continue
        y = np.pad(y, (0, total - len(y)))[:total]
        mix += y
        base = f"{i:02d}_{ascii_name(tr.name)}"
        while base in used:
            base += "_"
        used.add(base)
        stems.append(Stem(tr.name, f"stems/{base}.wav", y))
    if not stems:
        raise EngineError("BAD_REQUEST", "timeline trống")
    gain = 1.0
    if target_lufs is not None and math.isfinite(cur := dsp.loudness(mix, sr)):
        gain = dsp.db_to_gain(target_lufs - cur)
        mix = dsp.limit(mix * gain, sr, -1.0)
    elif float(np.max(np.abs(mix))) > 0.999:
        mix = dsp.limit(mix, sr, -0.3)
    # Stem nhân hệ số chuẩn hóa mà vượt 0 dBFS thì PCM sẽ vỡ tiếng: ghi cả bộ stem dạng 32-bit float (không chặn đỉnh)
    floats = gain != 1.0 and any(float(np.max(np.abs(s.audio))) * gain > 0.999 for s in stems)
    sub = "FLOAT" if floats else "PCM_24"

    safe = ascii_name(t.name, "evoice")
    d = unique_dir(out_parent, f"{safe}_Evoice")
    progress(0.6, "export")
    mix_file = f"{safe}_mix.wav"
    audio_io.save(d / mix_file, mix, sr, "PCM_24")
    for s in stems:
        audio_io.save(d / s.file, s.audio * gain, sr, sub)
    if srt_text:
        (d / f"{safe}.srt").write_text(srt_text, encoding="utf-8")
    xml, jsx = f"{safe}_Premiere.xml", f"{safe}_AfterEffects.jsx"
    depth = 32 if floats else 24
    (d / xml).write_text(fcp_xml(t.name, fps, width, height, frames, [(s.name, d / s.file) for s in stems], depth),
                         encoding="utf-8")
    lufs, peak = dsp.loudness(mix, sr), dsp.peak_db(mix)
    mix_label = f"{lufs:.1f} LUFS" if math.isfinite(lufs) else "mix"
    (d / jsx).write_text(ae_jsx(t.name, f, width, height, frames / f, mix_file, mix_label,
                                [(s.name, s.file) for s in stems], cues), encoding="utf-8")
    dur = frames / f
    (d / "HUONG_DAN.txt").write_text(README.format(
        name=t.name, dur=f"{int(dur // 60):02d}:{dur % 60:05.2f}", fps=fps, w=width, h=height,
        depth="32-bit float (stem)" if floats else "24-bit",
        mix_line=f"  {mix_file}   bản mix" + (f" ({target_lufs:g} LUFS)" if target_lufs is not None else ""),
        srt_line=f"  {safe}.srt   phụ đề" if srt_text else "  (chưa chép lời: không có phụ đề)",
        xml=xml, jsx=jsx,
        lufs_note=("\n  - Bản mix đã chuẩn hóa loudness, stem nhân cùng hệ số" +
                   (" (stem ghi 32-bit float vì sẽ vượt 0 dBFS — hạ fader master trong NLE)." if floats else "."))
        if target_lufs is not None else ""), encoding="utf-8")
    progress(0.95, "export")
    return {"dir": str(d), "stems": len(stems), "durationSec": round(dur, 3),
            "lufs": round(lufs, 1) if math.isfinite(lufs) else None,
            "peakDb": round(peak, 1) if math.isfinite(peak) else None, "floatStems": floats}


def zip_package(d: Path) -> Path:
    """Gói thành .zip để tải về (trình duyệt / không chọn được thư mục)."""
    return Path(shutil.make_archive(str(d), "zip", root_dir=d.parent, base_dir=d.name))
