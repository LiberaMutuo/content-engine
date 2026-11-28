"""The doctor command, tested from outside: what it prints and its exit code."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from content_engine.doctor import Check, report

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args, env=None):
    return subprocess.run([sys.executable, "-m", "content_engine", *args], cwd=ROOT,
                          capture_output=True, text=True, env=env)


def run_doctor(env=None):
    return run_cli("doctor", env=env)


def test_doctor_passes_in_a_prepared_session():
    r = run_doctor()
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.strip().splitlines()[-1] == "pronto"


def test_doctor_lists_every_requirement():
    out = run_doctor().stdout.lower()
    for name in ["ffmpeg", "libass", "arnndn", "modello voce", "faster-whisper", "yt-dlp", "deno", "opencv", "yunet", "effetti sonori", "anton", "inter", "emoji",
                 "blender"]:
        assert name in out, f"{name} missing from doctor output"


def test_a_missing_optional_requirement_does_not_block_the_session():
    text, ready = report([Check("ffmpeg e ffprobe", True), Check("blender", False, required=False)])
    assert ready
    assert text.splitlines()[-1] == "pronto"
    assert "assente blender" in text


def test_a_missing_required_requirement_blocks_the_session():
    text, ready = report([Check("ffmpeg e ffprobe", False, hint="installa ffmpeg")])
    assert not ready
    assert "MANCA   ffmpeg e ffprobe" in text


def test_doctor_fails_and_says_what_is_missing_without_ffmpeg(tmp_path):
    # A PATH holding only deno (python runs via sys.executable): ffmpeg and ffprobe disappear.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    if shutil.which("deno"):
        os.symlink(shutil.which("deno"), bindir / "deno")
    r = run_doctor(env=dict(os.environ, PATH=str(bindir)))
    assert r.returncode != 0
    assert "MANCA   ffmpeg e ffprobe" in r.stdout


def test_unknown_command_exits_with_error():
    r = run_cli("boh")
    assert r.returncode != 0


def test_setup_rejects_an_unknown_option_before_installing_anything():
    r = subprocess.run(["./setup.sh", "--blendr"], cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert r.returncode != 0
    assert "--blendr" in r.stdout + r.stderr
