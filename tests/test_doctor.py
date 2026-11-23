"""The doctor command, tested from outside: what it prints and its exit code."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_doctor(env=None):
    return subprocess.run([sys.executable, "-m", "content_engine", "doctor"], cwd=ROOT,
                          capture_output=True, text=True, env=env)


def test_doctor_passes_in_a_prepared_session():
    r = run_doctor()
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pronto" in r.stdout.lower()


def test_doctor_lists_every_requirement():
    out = run_doctor().stdout.lower()
    for name in ["ffmpeg", "libass", "arnndn", "faster-whisper", "yt-dlp", "deno", "opencv", "inter", "emoji", "blender"]:
        assert name in out, f"{name} non compare nel doctor"


def test_doctor_marks_blender_as_optional():
    line = next(l for l in run_doctor().stdout.lower().splitlines() if "blender" in l)
    assert "facoltativ" in line


def test_doctor_fails_and_says_what_is_missing_without_ffmpeg(tmp_path):
    # A PATH holding only python and deno: ffmpeg and ffprobe disappear.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in ["deno"]:
        found = shutil.which(tool)
        if found:
            os.symlink(found, bindir / tool)
    env = dict(os.environ, PATH=str(bindir))
    r = run_doctor(env)
    assert r.returncode != 0
    assert "manca" in r.stdout.lower() and "ffmpeg" in r.stdout.lower()


def test_unknown_command_exits_with_error():
    r = subprocess.run([sys.executable, "-m", "content_engine", "boh"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode != 0
