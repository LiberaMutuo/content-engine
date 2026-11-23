"""Checks that a session has everything the engine needs, and says it in plain Italian."""
import importlib.util
import shutil
import subprocess
from dataclasses import dataclass

FONTS = {
    "font Inter": "/usr/share/fonts/opentype/inter/Inter-Black.otf",
    "font Noto Color Emoji": "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
}


@dataclass
class Check:
    name: str
    ok: bool
    required: bool = True
    hint: str = ""


def _ffmpeg_filters():
    if not shutil.which("ffmpeg"):
        return ""
    try:
        return subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _has_module(name):
    return importlib.util.find_spec(name) is not None


def _font_ok(path):
    try:
        with open(path, "rb"):
            return True
    except OSError:
        return False


def run_checks():
    filters = _ffmpeg_filters()
    checks = [
        Check("ffmpeg e ffprobe", bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
              hint="installa ffmpeg (apt install ffmpeg)"),
        Check("ffmpeg con libass (sottotitoli)", " subtitles " in filters and " ass " in filters,
              hint="serve un ffmpeg compilato con libass"),
        Check("ffmpeg con arnndn (voce in primo piano)", " arnndn " in filters,
              hint="serve un ffmpeg con il filtro arnndn"),
        Check("faster-whisper (trascrizione)", _has_module("faster_whisper"), hint="lancia ./setup.sh"),
        Check("yt-dlp (download)", _has_module("yt_dlp"), hint="lancia ./setup.sh"),
        Check("deno (serve a yt-dlp per YouTube)", bool(shutil.which("deno")), hint="lancia ./setup.sh"),
        Check("opencv (volti e inquadratura)", _has_module("cv2"), hint="lancia ./setup.sh"),
        Check("numpy e pillow", _has_module("numpy") and _has_module("PIL"), hint="lancia ./setup.sh"),
    ]
    checks += [Check(name, _font_ok(path), hint="lancia ./setup.sh") for name, path in FONTS.items()]
    checks.append(Check("blender (bpy, facoltativo: solo per la Fase 3)", _has_module("bpy"), required=False,
                        hint="./setup.sh --blender"))
    return checks


def report(checks):
    lines = []
    for c in checks:
        if c.ok:
            lines.append(f"  ok      {c.name}")
        elif c.required:
            lines.append(f"  MANCA   {c.name}  ->  {c.hint}")
        else:
            lines.append(f"  assente {c.name}  ->  {c.hint}")
    missing = [c for c in checks if c.required and not c.ok]
    lines.append("")
    lines.append("pronto" if not missing else f"non pronto: mancano {len(missing)} requisiti obbligatori")
    return "\n".join(lines), not missing


def main():
    text, ready = report(run_checks())
    print(text)
    return 0 if ready else 1
