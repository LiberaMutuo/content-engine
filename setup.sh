#!/usr/bin/env bash
# Prepara una sessione nuova (cloud o Linux) per content-engine.
#   ./setup.sh            tutto il necessario per il motore remake
#   ./setup.sh --blender  in più Blender come modulo Python (~400 MB, serve Python 3.13)
set -euo pipefail
cd "$(dirname "$0")"

WITH_BLENDER=0
for arg in "$@"; do
  case "$arg" in
    --blender) WITH_BLENDER=1 ;;
    *) echo "opzione sconosciuta: $arg (l'unica opzione è --blender)"; exit 2 ;;
  esac
done

SUDO=""
[ "$(id -u)" != "0" ] && command -v sudo >/dev/null && SUDO="sudo"

# Il Python di sistema di Ubuntu chiede --break-system-packages; un Python di un venv o di CI no.
PIP_FLAGS=(-q)
[ "$(id -u)" = "0" ] && PIP_FLAGS+=(--root-user-action=ignore)
python3 -m pip install --help | grep -q -- --break-system-packages && PIP_FLAGS+=(--break-system-packages)
pip_install() { python3 -m pip install "${PIP_FLAGS[@]}" "$@"; }

has_font() { command -v fc-list >/dev/null && fc-list : family | grep -qi "$1"; }

# Pacchetti di sistema: ffmpeg e font, solo se mancano.
need_apt=()
command -v ffmpeg >/dev/null || need_apt+=(ffmpeg)
command -v fc-list >/dev/null || need_apt+=(fontconfig)
has_font "^Inter" || need_apt+=(fonts-inter)
has_font "Noto Color Emoji" || need_apt+=(fonts-noto-color-emoji)
if [ ${#need_apt[@]} -gt 0 ]; then
  echo "installo: ${need_apt[*]}"
  $SUDO apt-get update -qq
  $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${need_apt[@]}" >/dev/null
fi

pip_install -r requirements.txt
# OpenCV: la versione senza interfaccia grafica, solo se non ce n'è già una.
python3 -c "import cv2" 2>/dev/null || pip_install opencv-python-headless

if [ "$WITH_BLENDER" = "1" ]; then
  echo "installo Blender (bpy), qualche minuto..."
  if ! pip_install bpy; then
    echo "ERRORE: Blender (bpy) non installato. Serve Python 3.13, qui c'è $(python3 --version)."
    exit 1
  fi
fi

# Il modello della voce pulita (DeepFilterNet3, ~9 MB, versione fissata): una volta, nella cache di Hugging Face.
python3 -c "from content_engine.voice import model_paths; model_paths(download=True)" >/dev/null

python3 -m content_engine doctor
