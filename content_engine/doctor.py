"""Checks that a session has everything the engine needs, and says it in plain Italian."""
import importlib.util
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

# paths written out here on purpose: the doctor must run even when numpy or Pillow, which the modules that use
# these files need, are missing
ASSETS = Path(__file__).resolve().parents[1] / "assets"
SPEECH_MODEL = ASSETS / "models" / "speech.rnnn"
ANTON = ASSETS / "fonts" / "Anton-Regular.ttf"
ARCHIVO = ASSETS / "fonts" / "ArchivoBlack-Regular.ttf"
FONTS = {"font Inter": "Inter:black", "font Noto Color Emoji": "Noto Color Emoji"}
RUN_SETUP = "lancia ./setup.sh"
REINSTALL_FFMPEG = "questo ffmpeg è incompleto: reinstalla il pacchetto completo (apt install ffmpeg)"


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


def _font_ok(pattern):
    """True when fontconfig resolves `pattern` to a font whose family matches the pattern's family."""
    if not shutil.which("fc-match"):
        return False
    family = pattern.split(":")[0].lower()
    r = subprocess.run(["fc-match", "-f", "%{family}", pattern], capture_output=True, text=True)
    return r.returncode == 0 and family in r.stdout.lower()


def _face_model_loads():
    """True when OpenCV can load the YuNet face model shipped in assets/models."""
    if not _has_module("cv2"):
        return False
    try:
        import cv2
        from content_engine.reframe import MODEL
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        cv2.FaceDetectorYN.create(str(MODEL), "", (320, 240))
        return True
    except Exception:           # noqa: BLE001 - any failure means the model cannot be used
        return False


def _speech_filter_runs():
    """Runs the voice filter (arnndn) with our model on half a second of tone: proof it works at render time."""
    if not (shutil.which("ffmpeg") and SPEECH_MODEL.is_file()):
        return False
    model = str(SPEECH_MODEL).replace("\\", "/").replace(":", "\\:")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                        "-i", "sine=frequency=300:duration=0.5:sample_rate=48000",
                        "-af", f"arnndn=m='{model}'", "-f", "null", "-"], capture_output=True, text=True)
    return r.returncode == 0


def _clean_voice_ready():
    """The clean-voice model is in the cache and its graph loads (docs/adr/0010)."""
    try:
        from content_engine.voice import DeepFilter
        DeepFilter(download=False)
        return True
    except Exception:           # noqa: BLE001 - any failure means the clean voice cannot run
        return False


def _sounds_made():
    """True when our own sound effects can be made (they are synthesized, never downloaded)."""
    try:
        from content_engine import sfx
        return all(sfx.sound_file(name).is_file() for name in sfx.NAMES)
    except Exception:           # noqa: BLE001 - any failure means the sounds cannot be made
        return False


def run_checks():
    filters = _ffmpeg_filters()
    checks = [
        Check("ffmpeg e ffprobe", bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
              hint="installa ffmpeg (apt install ffmpeg)"),
        Check("ffmpeg con libass e drawtext (sottotitoli e scritte)",
              all(f" {name} " in filters for name in ("subtitles", "ass", "drawtext")), hint=REINSTALL_FFMPEG),
        Check("ffmpeg con arnndn (voce in primo piano)", " arnndn " in filters, hint=REINSTALL_FFMPEG),
        Check("modello voce speech.rnnn (arnndn lo usa davvero)", _speech_filter_runs(),
              hint="manca assets/models/speech.rnnn o il filtro non parte"),
        Check("voce pulita: modello DeepFilterNet3 (onnxruntime)", _clean_voice_ready(), hint=RUN_SETUP),
        Check("faster-whisper (trascrizione)", _has_module("faster_whisper"), hint=RUN_SETUP),
        Check("yt-dlp (download)", _has_module("yt_dlp"), hint=RUN_SETUP),
        Check("deno (serve a yt-dlp per YouTube)", bool(shutil.which("deno")), hint=RUN_SETUP),
        Check("opencv (volti e inquadratura)", _has_module("cv2"), hint=RUN_SETUP),
        Check("modello YuNet (cerca i volti per il ritaglio)", _face_model_loads(),
              hint="manca assets/models/face_detection_yunet_2023mar.onnx o opencv è troppo vecchio"),
        Check("numpy e pillow", _has_module("numpy") and _has_module("PIL"), hint=RUN_SETUP),
        Check("effetti sonori nostri (sintetizzati dal motore)", _sounds_made(),
              hint="numpy manca o la cartella assets/sfx non è scrivibile"),
        Check("font Anton (cartelli di salto temporale)", ANTON.is_file(), hint="manca assets/fonts/Anton-Regular.ttf"),
        Check("font Archivo Black (brand Bogdan Iancu e Buzzcut)", ARCHIVO.is_file(),
              hint="manca assets/fonts/ArchivoBlack-Regular.ttf"),
    ]
    checks += [Check(name, _font_ok(pattern), hint=RUN_SETUP) for name, pattern in FONTS.items()]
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
