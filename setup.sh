#!/usr/bin/env bash
# Prepara una sessione nuova (cloud o Linux) per content-engine.
#   ./setup.sh            tutto il necessario per il motore remake
#   ./setup.sh --blender  in più Blender come modulo Python (~400 MB, serve Python 3.13)
set -euo pipefail
cd "$(dirname "$0")"

SUDO=""
[ "$(id -u)" != "0" ] && command -v sudo >/dev/null && SUDO="sudo"

pip_install() {
  python3 -m pip install -q --break-system-packages "$@" 2>/dev/null || python3 -m pip install -q "$@"
}

# Pacchetti di sistema: ffmpeg e font, solo se mancano.
need_apt=()
command -v ffmpeg >/dev/null || need_apt+=(ffmpeg)
[ -f /usr/share/fonts/opentype/inter/Inter-Black.otf ] || need_apt+=(fonts-inter)
[ -f /usr/share/fonts/truetype/noto/NotoColorEmoji.ttf ] || need_apt+=(fonts-noto-color-emoji)
if [ ${#need_apt[@]} -gt 0 ]; then
  echo "installo: ${need_apt[*]}"
  $SUDO apt-get update -qq && $SUDO apt-get install -y -qq "${need_apt[@]}" >/dev/null
fi

pip_install -r requirements.txt
# OpenCV: la versione senza interfaccia grafica, solo se non ce n'è già una.
python3 -c "import cv2" 2>/dev/null || pip_install opencv-python-headless

if [ "${1:-}" = "--blender" ]; then
  echo "installo Blender (bpy), qualche minuto..."
  pip_install bpy || echo "attenzione: bpy non installato (serve Python 3.13: $(python3 --version))"
fi

python3 -m content_engine doctor
