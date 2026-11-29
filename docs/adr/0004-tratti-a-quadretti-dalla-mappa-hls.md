# 0004: i tratti a quadretti si misurano sui pezzi HLS originali della live

**Data:** 27/11/2026 · **Stato:** accettata

## Contesto
Nelle live Twitch, quando la connessione dello streamer cala, OBS abbassa il bitrate. In quei secondi l'immagine a 1080p diventa a quadretti e nessun filtro la recupera. La clip bobby_03_stunt dello Studio (23/11) è andata male anche per questo. La copia a 160p non lo mostra: a quella risoluzione i quadretti non si vedono.

Lo Studio misurava in due modi:
- `quality_map.py`: il peso di ogni pezzo HLS da ~10 s, letto con una richiesta HEAD, per scegliere;
- `hd_fetch.py`: i pacchetti, secondo per secondo, dei tratti scaricati, allargati di 1 s per parte, come controllo finale.

Le nostre sezioni HD non vanno bene per il secondo controllo. Per tagliarle esatte vengono ricodificate (`--force-keyframes-at-cuts`, ADR 0003), quindi il loro bitrate è il nostro, non quello dello streamer.

## Decisione
- Ogni Sorgente offre `blocky_spans(start, end, precise)`. Restituisce i tratti (`quality.Span`): a quadretti, con il Mbps più basso, oppure **non misurati** (`mbps` None). Per i file e per YouTube restituisce `None`: lì non si misura.
- La soglia è **1,6 Mbps** (`quality.LOW_MBPS`, quella dello Studio). Si misura sulla resa che il render scarica (`1080p60/1080p/…`), presa con `yt-dlp -g`.
- **Mappa**, per la Shortlist:
  - peso × 8 / durata di ogni pezzo, chiesto con una HEAD, 16 alla volta;
  - una live di 2 ore e mezza si misura in circa 9 s;
  - ogni pezzo si misura una volta, poi resta in `work/sources/twitch-<id>/quality.json`.
  - Un pezzo che non risponde resta "non misurato" e si richiede la volta dopo. Gli altri segni restano.
- **Controllo**, per il render (`precise`):
  - i pezzi originali sotto ogni Segmento, allargato di 0,5 s per parte, si scaricano una volta in `chunks/`;
  - si leggono secondo per secondo, come `hd_fetch.py`. Ogni secondo basso si allarga di 1 s per parte, anche nei pezzi vicini, che per questo si leggono anche loro. Un secondo senza immagine conta come 0 Mbps;
  - un pezzo scaricato a metà si scarta e conta come non misurato. Se la HEAD di un pezzo non ha risposto, il suo peso si prende dal file scaricato;
  - un Segmento si rifiuta se tocca un pezzo basso nella mappa o un secondo basso. Così si prende anche un calo di 2 secondi dentro un pezzo che in media è buono.
- **Meglio zero clip che una clip a quadretti.** Il render si ferma se un tratto dei suoi Segmenti non si può misurare. La Shortlist invece va avanti: segna "non misurato" o scrive una riga `attenzione:`.
- Solo **live intere**: prima del primo download e della prima misura, il VOD deve essere tra le trasmissioni passate del canale (`filter=archives`). Gli highlight e i video caricati si rifiutano, e anche i link delle clip.

## Conseguenze
- La Shortlist ragiona a pezzi da ~10 s. Un calo breve compare solo al render, che lo rifiuta indicando i secondi esatti. Sulla live di Bobby del 21/11 il controllo al secondo ha trovato cali che la mappa non vedeva, a 15:39, 50:16 e 1:11:30, e i fotogrammi HD li confermano tutti.
- La soglia vale per la resa 1080p. Se la live arriva al massimo a 720p, la stessa soglia è più severa del necessario. Se lo streamer trasmette sopra 1080p, la resa 1080p60 la ricodifica Twitch e il calo si vede meno nei pesi. È lo stesso limite dello Studio.
- La misura dice dove i quadretti ci sono di sicuro, non che il resto sia perfetto. Le clip si guardano comunque prima di consegnarle.
