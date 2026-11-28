"""The Cancello on synthetic clips, each built to fail one check (the spec's module seam), a good one that passes,
and the command line. Pictures: a scrolling test pattern (it changes all the time), a still frame (frozen), coarse
flicker (alive but never really changing), near-black flicker (dark)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from content_engine.captions import HEADER
from content_engine.gate import gate

ROOT = Path(__file__).resolve().parents[1]
LIVELY = "testsrc2=s={w}x{h}:r={fps}:d={d},scroll=h=0.004:v=0.002"
STILL = "testsrc2=s={w}x{h}:r={fps}:d=0.04,tpad=stop_mode=clone:stop_duration={d}"
FLICKER = "color=c=0x406080:s=135x240:r={fps}:d={d},noise=alls=4:allf=t,scale={w}:{h}:flags=neighbor"
DARK = "color=c=0x050505:s=135x240:r={fps}:d={d},noise=alls=12:allf=t,scale={w}:{h}:flags=neighbor"


def build_clip(folder, name="c", parts=((LIVELY, 8.0),), size=(1080, 1920), fps=30, audio="ok", captions=True):
    """out/<name>/<name>.mp4 (+ .ass) under `folder`: the picture `parts` one after the other, pink noise at about
    -14 LUFS ("ok"), 10 dB quieter ("quiet") or with 2.5 s of silence in the middle ("gap")."""
    out = folder / "out" / name
    out.mkdir(parents=True, exist_ok=True)
    w, h = size
    secs = sum(d for _, d in parts)
    cmd = ["ffmpeg", "-loglevel", "error", "-y"]
    for spec, d in parts:
        cmd += ["-f", "lavfi", "-i", spec.format(w=w, h=h, fps=fps, d=d)]
    level = {"ok": "", "quiet": ",volume=-10dB", "gap": f",volume='if(between(t,{secs / 2 - 1.25:.2f},"
                                                       f"{secs / 2 + 1.25:.2f}),0,1)':eval=frame"}[audio]
    cmd += ["-f", "lavfi", "-i", f"anoisesrc=c=pink:a=0.3:d={secs}:r=48000,aformat=channel_layouts=stereo,"
                                 f"loudnorm=I=-14:TP=-2:LRA=7{level}"]
    n = len(parts)
    graph = "".join(f"[{i}:v]setsar=1,format=yuv420p[p{i}];" for i in range(n))
    graph += "".join(f"[p{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]"
    cmd += ["-filter_complex", graph, "-map", "[v]", "-map", f"{n}:a", "-c:v", "libx264", "-preset", "ultrafast",
            "-r", str(fps), "-c:a", "aac", "-b:a", "160k", "-t", f"{secs}", str(out / f"{name}.mp4")]
    subprocess.run(cmd, check=True)
    lines = list(HEADER)
    style = "Pop" if captions else "Note"
    lines += [f"Dialogue: 1,0:00:{t:05.2f},0:00:{t + 0.8:05.2f},{style},,0,0,0,,WORD {t:.0f}"
              for t in range(int(secs) - 1)]
    (out / f"{name}.ass").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out / f"{name}.mp4"


def failed(result):
    return {c.name for c in result.checks if not c.ok}


def test_a_good_clip_passes(tmp_path):
    result = gate(build_clip(tmp_path))
    assert result.ok and failed(result) == set(), [c for c in result.checks if not c.ok]


@pytest.mark.parametrize("kwargs, check", [
    ({"size": (720, 1280)}, "formato"),
    ({"parts": ((LIVELY, 5.0),)}, "durata"),
    ({"parts": ((STILL, 1.3), (LIVELY, 7.0))}, "apertura"),
    ({"parts": ((LIVELY, 3.0), (DARK, 2.6), (LIVELY, 3.0))}, "buio"),
    ({"parts": ((LIVELY, 3.0), (STILL, 2.6), (LIVELY, 3.0))}, "fermo"),
    ({"parts": ((LIVELY, 2.0), (FLICKER, 4.0), (LIVELY, 2.5))}, "cambi"),
    ({"captions": False}, "sottotitoli"),
    ({"audio": "quiet"}, "audio"),
    ({"audio": "gap"}, "audio"),
])
def test_a_clip_built_to_fail_one_check_is_discarded_for_that_reason(tmp_path, kwargs, check):
    result = gate(build_clip(tmp_path, **kwargs))
    assert not result.ok and failed(result) == {check}, [(c.name, c.detail) for c in result.checks if not c.ok]
    assert any(check in r for r in result.reasons)


def test_a_dark_card_shorter_than_2_seconds_is_fine(tmp_path):
    assert gate(build_clip(tmp_path, parts=((LIVELY, 3.0), (DARK, 1.0), (LIVELY, 4.0)))).ok


def test_the_review_sheet_shows_frames_across_the_clip_and_the_verdict(tmp_path):
    clip = build_clip(tmp_path, parts=((LIVELY, 3.0), (STILL, 2.6), (LIVELY, 3.0)))
    result = gate(clip)
    sheet = Image.open(result.sheet)
    assert result.sheet == clip.with_suffix(".review.png")
    assert sheet.width == 10 * 216 and sheet.height > 384
    report = json.loads(clip.with_suffix(".gate.json").read_text())
    assert report["ok"] is False and any("fermo" in r for r in report["reasons"])


def test_durations_come_from_the_command_when_a_channel_wants_other_limits(tmp_path):
    clip = build_clip(tmp_path)
    result = gate(clip, max_secs=6)
    assert not result.ok and failed(result) == {"durata"}


def test_the_game_panel_of_the_clip_is_checked_on_its_own(tmp_path):
    """Game panel frozen-ish (flicker) for 4 s while the webcam below keeps moving: the whole frame changes,
    the panel does not. The render tells the Cancello where the panel is (work/<id>/clip.json)."""
    out = tmp_path / "out" / "c"
    out.mkdir(parents=True)
    top = "[0:v]setsar=1[t0];[1:v]setsar=1[t1];[2:v]setsar=1[t2];[t0][t1][t2]concat=n=3:v=1:a=0[top]"
    cmd = ["ffmpeg", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", LIVELY.format(w=1080, h=1010, fps=30, d=2.0),
           "-f", "lavfi", "-i", FLICKER.format(w=1080, h=1010, fps=30, d=4.0),
           "-f", "lavfi", "-i", LIVELY.format(w=1080, h=1010, fps=30, d=2.5),
           "-f", "lavfi", "-i", LIVELY.format(w=1080, h=910, fps=30, d=8.5),
           "-f", "lavfi", "-i", "anoisesrc=c=pink:a=0.3:d=8.5:r=48000,aformat=channel_layouts=stereo,"
                                "loudnorm=I=-14:TP=-2:LRA=7",
           "-filter_complex", top + ";[3:v]setsar=1[bottom];[top][bottom]vstack,format=yuv420p[v]",
           "-map", "[v]", "-map", "4:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-t", "8.5",
           str(out / "c.mp4")]
    subprocess.run(cmd, check=True)
    lines = list(HEADER) + [f"Dialogue: 1,0:00:{t:05.2f},0:00:{t + 0.8:05.2f},Pop,,0,0,0,,W" for t in range(8)]
    (out / "c.ass").write_text("\n".join(lines) + "\n")
    assert gate(out / "c.mp4").ok                                          # whole frame: it changes
    (tmp_path / "work" / "c").mkdir(parents=True)
    (tmp_path / "work" / "c" / "clip.json").write_text(json.dumps({"layout": "split", "panel": [0, 0, 1080, 1010]}))
    assert failed(gate(out / "c.mp4")) == {"cambi"}


def test_render_tells_the_cancello_where_the_game_panel_is(tmp_path, monkeypatch):
    from content_engine.recipe import load_recipe
    from content_engine.render import render
    from tests.media import make_game_video
    make_game_video(tmp_path / "game.mp4", secs=2.0)
    (tmp_path / "parole.json").write_text(json.dumps({"language": "en", "words": []}))
    (tmp_path / "r.json").write_text(json.dumps({"id": "g", "source": "game.mp4", "rights": "campagna",
                                                 "transcript": "parole.json", "segments": [[0.0, 2.0]],
                                                 "layout": "facefirst", "face": [0.0, 0.056, 0.15, 0.224],
                                                 "beats": {"payoff": [1.0]}}))
    monkeypatch.chdir(tmp_path)
    render(load_recipe(tmp_path / "r.json"))
    info = json.loads((tmp_path / "work" / "g" / "clip.json").read_text())
    assert info["layout"] == "facefirst" and info["panel"] == [0, 820, 1080, 1920] and info["payoffs"] == [1.0]


def run_gate(*args, cwd):
    return subprocess.run([sys.executable, "-m", "content_engine", "gate", *map(str, args)], cwd=cwd,
                          capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(ROOT)))


def test_the_command_says_ok_or_discarded_with_the_reasons(tmp_path):
    good = run_gate(build_clip(tmp_path, "buona"), cwd=tmp_path)
    assert good.returncode == 0 and "esito: ok" in good.stdout
    bad = run_gate(build_clip(tmp_path, "brutta", audio="quiet"), cwd=tmp_path)
    assert bad.returncode == 2 and "esito: scartata" in bad.stdout and "audio" in bad.stdout
    assert "review.png" in bad.stdout
    missing = run_gate(tmp_path / "nessuna.mp4", cwd=tmp_path)
    assert missing.returncode == 1 and "Traceback" not in missing.stderr


def test_claude_md_and_the_sheet_list_the_visual_check():
    from content_engine.gate import LOOK
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    for item in ("volto nel quadro", "hook leggibile", "logo che non copre l'azione", "payoff visibile"):
        assert item in text and item in LOOK
