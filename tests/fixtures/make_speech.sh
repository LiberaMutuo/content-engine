#!/usr/bin/env bash
# Rigenera le fixture vocali dei test con la voce sintetica di espeak-ng.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
espeak-ng -v it -s 140 -w "$tmp/it.wav" "Ciao a tutti. Oggi vi mostro come si monta una clip verticale per TikTok, in meno di un minuto."
espeak-ng -v en-us -s 145 -w "$tmp/en.wav" "Hello everyone. Today I will show you how to edit a vertical clip for TikTok in under one minute."
for l in it en; do
  ffmpeg -loglevel error -y -i "$tmp/$l.wav" -ac 1 -ar 24000 -c:a libopus -b:a 24k "speech_$l.opus"
done
rm -rf "$tmp"
