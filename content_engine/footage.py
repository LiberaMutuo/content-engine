"""The girato (docs/adr/0009): Bogdan's own takes, one or more files in order or a folder of them, made into the
one file the engine works on, work/<id>/girato.mp4: in order, at one size, 30 fps, SDR, with their sound at
48 kHz. The originals are only read."""
import json
import os
import re
import subprocess
from pathlib import Path

from content_engine.errors import FootageError
from content_engine.ids import slug
from content_engine.media import frame_size

VIDEO = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts", ".3gp"}
FPS = 30                        # the talk layouts come out at 30
SHORT_SIDE = 1080               # a vertical take wider than a Clip is brought to the Clip's width
TALL_SIDE = 1920                # a wide one to the Clip's height, so a 9:16 crop of it stays sharp
HDR = {"arib-std-b67", "smpte2084"}     # HLG (iPhone) and PQ
TO_SDR = "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0," \
         "zscale=t=bt709:m=bt709:r=tv"
PRESET = os.environ.get("CONTENT_ENGINE_X264_PRESET", "veryfast")
CRF = 16                        # a working copy: close to the original, the Clip is encoded again


def _natural(path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path.name)]


def footage_files(refs, base):
    """The files of a girato, in order: each ref is a file or a folder (its videos, in natural order: 2 before
    10), relative to `base`."""
    files = []
    for ref in refs:
        path = (Path(base) / ref).resolve()
        if path.is_dir():
            found = sorted((p for p in path.iterdir() if p.is_file() and p.suffix.lower() in VIDEO), key=_natural)
            if not found:
                raise FootageError(f"nella cartella {path} non c'è nessun video")
            files += found
        elif path.is_file():
            if path.suffix.lower() not in VIDEO:
                raise FootageError(f"{path.name} non è un video (vanno: {', '.join(sorted(VIDEO))})")
            files.append(path)
        else:
            raise FootageError(f"girato non trovato: {path}")
    doubles = sorted({p.name for p in files if files.count(p) > 1})
    if doubles:
        raise FootageError(f"{', '.join(doubles)} è due volte nel girato: ogni file una volta sola")
    return files


def default_id(refs, base):
    """The folder of work of a girato with no --id: the folder's name, or the first file's."""
    first = (Path(base) / refs[0]).resolve()
    return slug(first.name if first.is_dir() else first.stem, fallback="girato")


def identity(files):
    """What makes two girati the same: the names and sizes of their files, in order (a project folder that was
    moved or copied keeps its work)."""
    return [[p.name, p.stat().st_size] for p in files]


def working_size(w, h):
    """The size of the working copy for a take shown at w×h: never bigger than a vertical Clip needs."""
    scale = min(1.0, SHORT_SIDE / w) if h >= w else min(1.0, TALL_SIDE / h)
    return round(w * scale / 2) * 2, round(h * scale / 2) * 2


def _probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,color_transfer", "-of", "json",
                        str(path)], capture_output=True, text=True)
    try:
        found = json.loads(r.stdout)["streams"]
    except (json.JSONDecodeError, KeyError):
        raise FootageError(f"non riesco a leggere {path.name}: è un video valido?")
    kinds = {s.get("codec_type") for s in found}
    if "video" not in kinds:
        raise FootageError(f"{path.name} non ha video")
    if "audio" not in kinds:
        raise FootageError(f"{path.name} non ha audio: un girato senza voce non si taglia")
    return next(s for s in found if s.get("codec_type") == "video").get("color_transfer")


def make_copy(files, out):
    """Write the working copy of the girato `files` to `out`; its notices for Bogdan."""
    out = Path(out)
    transfers = [_probe(p) for p in files]
    shown = [frame_size(p) for p in files]
    first = shown[0]
    w, h = working_size(*first)
    cmd, chains, notices = ["ffmpeg", "-y", "-loglevel", "error"], [], []
    for k, (path, transfer) in enumerate(zip(files, transfers)):
        cmd += ["-i", str(path)]
        if shown[k][0] * first[1] != shown[k][1] * first[0]:
            notices.append(f"{path.name} è {shown[k][0]}×{shown[k][1]}, un'altra forma rispetto a {files[0].name}: "
                           "l'ho messo nel quadro con le bande nere")
        sdr = ""
        if transfer in HDR:
            sdr = TO_SDR + ","
            notices.append(f"{path.name} è in HDR: l'ho portato a SDR. Se i colori escono strani, registra senza "
                           "HDR (iPhone: Impostazioni › Fotocamera › Registra video › Video HDR)")
        chains.append(f"[{k}:v]{sdr}scale={w}:{h}:force_original_aspect_ratio=decrease,"
                      f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS},format=yuv420p[v{k}];"
                      f"[{k}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{k}]")
    n = len(files)
    chains.append("".join(f"[v{k}][a{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=1[v][a]")
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.stem + ".part" + out.suffix)
    cmd += ["-filter_complex", ";".join(chains), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", PRESET,
            "-crf", str(CRF), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(part)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        part.unlink(missing_ok=True)
        tail = "\n".join(r.stderr.strip().splitlines()[-6:]) or f"codice {r.returncode}"
        raise FootageError(f"ffmpeg non è riuscito a unire il girato:\n{tail}")
    part.replace(out)
    return notices
