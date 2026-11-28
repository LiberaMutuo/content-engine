"""The Cancello on synthetic clips, each built to fail one check (the spec's module seam), a good one that passes,
and the command line. Pictures: a scrolling test pattern (it changes all the time), a still frame (frozen), coarse
flicker (alive but never really changing), near-black flicker (dark). A game clip has its game panel on top
(1080x1010, what the render writes in work/<id>/clip.json for `split`) and a lively webcam below."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from content_engine.captions import HEADER
from content_engine.errors import EngineError
from content_engine.gate import BY_EYE, gate

ROOT = Path(__file__).resolve().parents[1]
LIVELY = "testsrc2=s={w}x{h}:r={fps}:d={d},scroll=h=0.004:v=0.002"
STILL = "testsrc2=s={w}x{h}:r={fps}:d=0.04,tpad=stop_mode=clone:stop_duration={d}"
FLICKER = "color=c=0x406080:s=135x240:r={fps}:d={d},noise=alls=4:allf=t,scale={w}:{h}:flags=neighbor"
DARK = "color=c=0x050505:s=135x240:r={fps}:d={d},noise=alls=12:allf=t,scale={w}:{h}:flags=neighbor"
SPLIT = {"layout": "split", "panel": [0, 0, 1080, 1010]}
AUDIO = {"ok": "", "quiet": ",volume=-10dB",
         "gap": ",volume='if(between(t,{a:.2f},{b:.2f}),0,1)':eval=frame",
         "peak": ",volume='if(between(t,4,4.01),10,1)':eval=frame"}


def build_clip(folder, name="c", parts=((LIVELY, 8.0),), size=(1080, 1920), fps=30, audio="ok", captions=True,
               burn=False, game=False, panel_filter="", info=None):
    """out/<name>/<name>.mp4 (+ .ass) under `folder`: the picture `parts` one after the other (only in the game
    panel with `game`, then `panel_filter` over the panel), the subtitles burned in with `burn`, pink noise at
    about -14 LUFS ("ok"), 10 dB quieter ("quiet"), 2.5 s of silence in the middle ("gap"), a 10 ms spike
    ("peak") or no audio ("none"); `info` becomes work/<name>/clip.json."""
    out = folder / "out" / name
    out.mkdir(parents=True, exist_ok=True)
    w, h = size
    top_h = 1010 if game else h
    secs = sum(d for _, d in parts)
    lines = list(HEADER) + [f"Dialogue: 1,0:00:{t:05.2f},0:00:{t + 0.8:05.2f},{'Pop' if captions else 'Note'},,0,0,0,,"
                            f"WORD {t:.0f}" for t in range(int(secs) - 1)]
    (out / f"{name}.ass").write_text("\n".join(lines) + "\n", encoding="utf-8")
    cmd = ["ffmpeg", "-loglevel", "error", "-y"]
    for spec, d in parts:
        cmd += ["-f", "lavfi", "-i", spec.format(w=w, h=top_h, fps=fps, d=d)]
    n = len(parts)
    graph = "".join(f"[{i}:v]setsar=1,format=yuv420p[p{i}];" for i in range(n))
    graph += "".join(f"[p{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0{',' + panel_filter if panel_filter else ''}"
    if game:
        cmd += ["-f", "lavfi", "-i", LIVELY.format(w=w, h=h - top_h, fps=fps, d=secs)]
        graph += f"[top];[{n}:v]setsar=1,format=yuv420p[cam];[top][cam]vstack"
        n += 1
    graph += f",ass={out / f'{name}.ass'}[v]" if burn else "[v]"
    maps = ["-map", "[v]"]
    if audio != "none":
        level = AUDIO[audio].format(a=secs / 2 - 1.25, b=secs / 2 + 1.25)
        cmd += ["-f", "lavfi", "-i", f"anoisesrc=c=pink:a=0.3:d={secs}:r=48000,aformat=channel_layouts=stereo,"
                                     f"loudnorm=I=-14:TP=-2:LRA=7{level}"]
        maps += ["-map", f"{n}:a", "-c:a", "aac", "-b:a", "160k"]
    cmd += ["-filter_complex", graph, *maps, "-c:v", "libx264", "-preset", "ultrafast", "-r", str(fps),
            "-t", f"{secs}", str(out / f"{name}.mp4")]
    subprocess.run(cmd, check=True)
    if info is not None:
        (folder / "work" / name).mkdir(parents=True, exist_ok=True)
        (folder / "work" / name / "clip.json").write_text(json.dumps(info), encoding="utf-8")
    return out / f"{name}.mp4"


def failed(result):
    return {c.name for c in result.checks if not c.ok}


def why(result):
    return [(c.name, c.detail) for c in result.checks if not c.ok]


def test_a_good_clip_passes(tmp_path):
    result = gate(build_clip(tmp_path, burn=True))
    assert result.ok and failed(result) == set(), why(result)


def test_a_good_game_clip_passes(tmp_path):
    result = gate(build_clip(tmp_path, game=True, burn=True, info=SPLIT))
    assert result.ok and not result.notices, why(result)


@pytest.mark.parametrize("kwargs, check", [
    ({"size": (720, 1280)}, "formato"),
    ({"fps": 25}, "formato"),
    ({"parts": ((LIVELY, 5.0),)}, "durata"),
    ({"parts": ((STILL, 1.3), (LIVELY, 7.0))}, "apertura"),
    ({"parts": ((LIVELY, 3.0), (DARK, 2.6), (LIVELY, 3.0))}, "buio"),
    ({"parts": ((LIVELY, 3.0), (STILL, 2.6), (LIVELY, 3.0))}, "fermo"),
    ({"parts": ((LIVELY, 2.0), (FLICKER, 4.0), (LIVELY, 2.5))}, "cambi"),
    ({"captions": False}, "sottotitoli"),
    ({"audio": "quiet"}, "audio"),
    ({"audio": "gap"}, "audio"),
    ({"audio": "peak"}, "audio"),
    ({"audio": "none"}, "audio"),
])
def test_a_clip_built_to_fail_one_check_is_discarded_for_that_reason(tmp_path, kwargs, check):
    result = gate(build_clip(tmp_path, **kwargs))
    assert not result.ok and failed(result) == {check}, why(result)
    assert any(check in r for r in result.reasons)


def test_a_dark_card_shorter_than_2_seconds_is_fine(tmp_path):
    assert gate(build_clip(tmp_path, parts=((LIVELY, 3.0), (DARK, 1.0), (LIVELY, 4.0)))).ok


def test_subtitles_over_a_frozen_talk_picture_do_not_make_it_move(tmp_path):
    result = gate(build_clip(tmp_path, parts=((STILL, 8.0),), burn=True))
    assert {"apertura", "fermo", "cambi"} <= failed(result), why(result)


TALK_TEXTS = {"layout": "center", "panel": [0, 0, 1080, 1920], "texts": [[50, 450], [830, 1090]]}
HOOK_LATE = "drawbox=x=140:y=150:w=800:h=200:color=white:t=fill:enable='gte(t,0.3)'"


def test_a_hook_appearing_over_a_frozen_talk_picture_is_not_a_change(tmp_path):
    """The hook box pops in at 0.3 s and the subtitles change every second (rows the render tells the Cancello)."""
    result = gate(build_clip(tmp_path, parts=((STILL, 8.0),), burn=True, panel_filter=HOOK_LATE, info=TALK_TEXTS),
                  min_secs=7)
    assert {"apertura", "fermo", "cambi"} <= failed(result), why(result)


def test_texts_over_a_dark_talk_picture_do_not_light_it(tmp_path):
    result = gate(build_clip(tmp_path, parts=((DARK, 8.0),), burn=True, panel_filter=HOOK_LATE, info=TALK_TEXTS),
                  min_secs=7)
    assert "buio" in failed(result), why(result)


def test_the_game_panel_of_the_clip_is_checked_on_its_own(tmp_path):
    """Game panel alive but not changing (flicker) for 4 s while the webcam below keeps moving: the whole frame
    changes, the panel does not."""
    parts = ((LIVELY, 2.0), (FLICKER, 4.0), (LIVELY, 2.5))
    assert gate(build_clip(tmp_path, "intero", parts=parts, game=True)).ok
    assert failed(gate(build_clip(tmp_path, "pannello", parts=parts, game=True, info=SPLIT))) == {"cambi"}


def test_a_slow_zoom_on_a_frozen_game_is_not_a_change(tmp_path):
    drift = "zoompan=z='1+0.06*in/255':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1010:fps=30"
    result = gate(build_clip(tmp_path, parts=((STILL, 8.5),), game=True, panel_filter=drift, info=SPLIT))
    assert {"apertura", "cambi"} <= failed(result), why(result)


def test_the_payoff_flash_is_not_a_change_in_the_opening(tmp_path):
    flash = "eq=brightness='0.55*between(t,0.5,0.55)+0.25*between(t,0.55,0.63)':eval=frame"
    parts = ((STILL, 1.3), (LIVELY, 7.0))
    seen = gate(build_clip(tmp_path, "senza", parts=parts, game=True, panel_filter=flash, info=SPLIT))
    assert "apertura" not in failed(seen)                               # without being told, the flash counts
    told = gate(build_clip(tmp_path, "con", parts=parts, game=True, panel_filter=flash,
                           info={**SPLIT, "payoffs": [0.5], "flashes": [[0.5, 0.63]]}))
    assert failed(told) == {"apertura"}, why(told)


def test_a_bright_box_over_a_dark_game_does_not_light_it(tmp_path):
    box = "drawbox=x=90:y=700:w=900:h=310:color=white:t=fill"
    result = gate(build_clip(tmp_path, parts=((LIVELY, 3.0), (DARK, 2.6), (LIVELY, 3.0)), game=True,
                             panel_filter=box, info=SPLIT))
    assert failed(result) == {"buio"}, why(result)


def test_durations_follow_the_layout_kind_or_the_command(tmp_path):
    talk = gate(build_clip(tmp_path, "parlato", info={"layout": "center", "panel": [0, 0, 1080, 1920]}))
    assert failed(talk) == {"durata"} and "15–45" in talk.reasons[0]
    assert gate(talk.clip, min_secs=7).ok
    game = gate(build_clip(tmp_path, "gioco", parts=((LIVELY, 19.0),), game=True, info=SPLIT))
    assert failed(game) == {"durata"} and "8–18" in game.reasons[0]
    profile = gate(build_clip(tmp_path, "profilo", info={**SPLIT, "durations": [9, None]}))        # from the Profilo
    assert failed(profile) == {"durata"} and "9–60" in profile.reasons[0]                      # not 9–18
    with pytest.raises(EngineError, match="minima"):
        gate(profile.clip, min_secs=20, max_secs=10)


def test_without_the_render_info_the_cancello_says_so(tmp_path):
    result = gate(build_clip(tmp_path))
    assert any("clip.json" in n for n in result.notices)
    broken = gate(build_clip(tmp_path, "rotto", info={"layout": 3, "panel": "x", "payoffs": None, "flashes": 7,
                                                      "texts": [[1, "a"], 5]}))
    assert broken.ok and any("clip.json" in n for n in broken.notices)
    no_panel = gate(build_clip(tmp_path, "senza", game=True, info={"layout": "split", "panel": [0, 0, 1e309, 9]}))
    assert any("pannello gioco" in n for n in no_panel.notices)


def test_the_review_sheet_shows_frames_across_the_clip_and_the_verdict(tmp_path):
    clip = build_clip(tmp_path, parts=((LIVELY, 3.0), (STILL, 2.6), (LIVELY, 3.0)), game=True,
                      info={**SPLIT, "payoffs": [4.9, 5.0]})
    result = gate(clip)
    sheet = Image.open(result.sheet)
    assert result.sheet == clip.with_suffix(".review.png")
    assert sheet.width == 10 * 216 and sheet.height > 384
    report = json.loads(clip.with_suffix(".gate.json").read_text())
    assert report["ok"] is False and any("fermo" in r for r in report["reasons"])
    frames = report["frames"]
    assert len(frames) == 10 and frames == sorted(frames) and frames[0] == 0.2
    assert 5.05 in frames and 5.15 in frames                             # just after each payoff


def test_render_tells_the_cancello_where_the_game_panel_is(tmp_path, monkeypatch):
    from content_engine.recipe import load_recipe
    from content_engine.render import render
    from tests.media import make_game_video
    make_game_video(tmp_path / "game.mp4", secs=2.0)
    (tmp_path / "parole.json").write_text(json.dumps({"language": "en", "words": []}))
    (tmp_path / "r.json").write_text(json.dumps({"id": "g", "source": "game.mp4", "rights": "campagna",
                                                 "transcript": "parole.json", "segments": [[0.0, 2.0]],
                                                 "layout": "facefirst", "face": [0.0, 0.056, 0.15, 0.224],
                                                 "beats": {"payoff": [1.0]}, "fx": ["flash"]}))
    monkeypatch.chdir(tmp_path)
    render(load_recipe(tmp_path / "r.json"))
    info = json.loads((tmp_path / "work" / "g" / "clip.json").read_text())
    assert info == {"layout": "facefirst", "panel": [0, 820, 1080, 1920], "payoffs": [1.0],
                    "flashes": [[1.0, 1.13]], "texts": [[1260, 1520]]}             # the subtitles' rows


def run_gate(*args, cwd):
    return subprocess.run([sys.executable, "-m", "content_engine", "gate", *map(str, args)], cwd=cwd,
                          capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(ROOT)))


def test_the_command_says_ok_or_discarded_with_the_reasons(tmp_path):
    good = run_gate(build_clip(tmp_path, "buona"), cwd=tmp_path)
    assert good.returncode == 0 and "esito: ok" in good.stdout and "attenzione:" in good.stdout
    bad = run_gate(build_clip(tmp_path, "brutta", audio="quiet"), cwd=tmp_path)
    assert bad.returncode == 3 and "esito: scartata" in bad.stdout and "audio" in bad.stdout
    assert "review.png" in bad.stdout
    missing = run_gate(tmp_path / "nessuna.mp4", cwd=tmp_path)
    assert missing.returncode == 1 and "Traceback" not in missing.stderr and "out/<id>/<id>.mp4" in missing.stderr
    wrong = run_gate("--min", "abc", tmp_path / "x.mp4", cwd=tmp_path)
    assert wrong.returncode == 2                                          # a wrong command is not a discarded clip


def test_claude_md_and_the_sheet_list_the_visual_check():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    for item in ("volto nel quadro", "hook leggibile", "logo che non copre l'azione", "payoff visibile"):
        assert item in text and item in BY_EYE
