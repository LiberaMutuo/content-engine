# 0003: il Sorgente è una timeline più sezioni HD, non un solo file

**Data:** 27/11/2026 · **Stato:** accettata

## Contesto
La spec della Fase 1 dice che ogni adattatore "consegna un Sorgente mp4 locale". Con i link (YouTube, poi Twitch) un solo file non va: scaricare in HD una live di 6 ore per farne tre clip da 30 secondi intasa la sessione (storia 4) e non serve.

## Decisione
Un Sorgente (`content_engine.sources.Source`) offre:
- `streams()`: le durate della timeline, senza scaricare nulla se la copia leggera non c'è ancora;
- `path`: un file locale con la timeline intera, per trascrivere e fare le anteprime. Per un link è la **copia leggera** (video ≤360p, audio pieno), scaricata la prima volta che serve;
- `prepare(segments)` e `clip_input(a, b)`: il file nella qualità migliore che contiene i secondi a..b e il suo istante di partenza. Per un link sono **sezioni HD** (≤1080p) tagliate esattamente (`--force-keyframes-at-cuts`), con un margine, unite quando i segmenti sono vicini, riusate se ne coprono già uno.

Per un file locale tutte e tre le cose sono il file stesso. Gli adattatori a link derivano da `DownloadedSource` (download, cache in `work/sources/<nome>/`, errori in italiano): YouTube (ticket 05) e Twitch (ticket 06, copia a 160p e HD a 1080p).

Il render di un link non scarica la copia leggera se non serve: le durate arrivano dai metadati, e sui video oltre i 30 minuti la trascrizione dei segmenti si fa sulle sezioni HD.

## Conseguenze
- Una Ricetta scrive come `source` il link, non un file: il render scarica da solo i secondi in HD.
- Dalle sessioni cloud YouTube blocca i download (controllo anti-bot sui datacenter): da lì i video YouTube vanno passati come file. Il motore non prova ad aggirare il blocco e non usa cookie di account.
