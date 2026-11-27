# 0004: i tratti a quadretti si trovano dal peso dei pezzi HLS della live

**Data:** 27/11/2026 · **Stato:** accettata

## Contesto
Nelle live Twitch, quando la connessione dello streamer cala, OBS abbassa il bitrate. In quei secondi l'immagine a 1080p diventa a quadretti e nessun filtro la recupera. La clip bobby_03_stunt dello Studio (23/11) è andata male anche per questo. La copia leggera a 160p non lo mostra: a quella risoluzione i quadretti non si vedono.

Lo Studio misurava i secondi in due modi:
- `quality_map.py`: il peso di ogni pezzo HLS da ~10 s, letto con una richiesta HEAD;
- `hd_fetch.py`: i pacchetti dei secondi scaricati in HD.

Qui il secondo modo non funziona. Le sezioni HD vengono ricodificate per tagliarle esatte (`--force-keyframes-at-cuts`, ADR 0003), quindi il loro bitrate è il nostro, non quello dello streamer.

## Decisione
- Il Sorgente offre `blocky_spans(start, end)`: i tratti con il bitrate sotto **1,6 Mbps** (`LOW_MBPS`, la soglia dello Studio), come `[(da, a, Mbps minimo)]`. Per i file e per YouTube restituisce `None`: lì non si misura.
- Twitch li ricava dalla playlist della resa che il render scarica (`1080p60/1080p/…`, preso con `yt-dlp -g`). Calcola peso × 8 / durata di ogni pezzo, chiedendo il peso con una HEAD, 16 alla volta. Una live di 2 ore e mezza si misura in circa 9 s, senza scaricare video.
- Ogni pezzo si misura una volta sola, poi resta in `work/sources/twitch-<id>/quality.json`.
- La **Shortlist** li segna:
  - riga generale in `SHORTLIST.md`;
  - riga "A quadretti" per ogni Candidato toccato;
  - campo `blocky` in `shortlist.json`;
  - banda rossa sui fotogrammi delle anteprime.
- Il **render** rifiuta un Segmento che tocca un tratto a quadretti, prima di scaricare l'HD.
- Se la misura non riesce, Shortlist e render vanno avanti con una riga `attenzione:`. Un pezzo che non risponde resta sconosciuto: non conta come quadretti e non conta come buono.

## Conseguenze
- La misura è per pezzi da ~10 s. Un calo di 2 secondi dentro un pezzo buono può sfuggire, e un pezzo segnato può avere qualche secondo buono. È lo stesso limite dello Studio, che lo usa ogni giorno. Per tagliare al secondo servirebbe scaricare i pezzi originali senza ricodificarli.
- La soglia vale per la resa 1080p. Se una live arriva al massimo a 720p, la stessa soglia è più severa del necessario.
