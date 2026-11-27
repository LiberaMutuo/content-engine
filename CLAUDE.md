# content-engine: regole per chi ci lavora

Strumenti di creazione contenuti di Bogdan (motore remake, fabbrica faceless, Blender 3D). I messaggi a Bogdan sono in italiano, brevi e concreti: niente gergo tecnico se non serve. Codice e nomi nel codice in inglese, documenti e commit in italiano.

## Regole fisse (non negoziabili)
- **Solo contenuti con i diritti**: campagne di clipping, materiale dei clienti dell'agenzia, materiale di Bogdan. Mai video di altri creator presi senza permesso.
- **Non pubblicare mai** su nessuna piattaforma. Le clip si consegnano a Bogdan, che le guarda e le pubblica.
- **Niente musica di terzi incisa** nelle clip: il suono si aggiunge dall'app.
- **Nessuna spesa** (API, crediti, GPU a noleggio, abbonamenti) senza l'ok esplicito di Bogdan. Tetto: 50 €/mese.
- `wastedclips-studio` non si tocca da qui: è la produzione di ogni mattina. Il codice si copia e si adatta, non si importa.
- Video, audio e lavori intermedi non vanno mai nel repository (`work/`, `out/`). Unica eccezione: le piccole fixture sintetiche dei test in `tests/fixtures/`, fatte da noi (vedi il loro README).

## Flusso di lavoro
1. Il piano è in `docs/PIANO.md`. Ogni fase ha una spec e i suoi ticket su GitHub Issues.
2. **Un ticket alla volta**, solo se tutti i ticket che lo bloccano sono chiusi.
3. Branch `ticket/NN-slug` partendo da `dev` aggiornato. Mai lavorare direttamente su `dev` o `main`.
4. Test prima del codice (skill `tdd`), alle cuciture concordate nella spec. `python3 -m pytest` deve essere verde prima della PR.
5. PR verso `dev` con il template della skill `pr`, poi `code-review`, poi merge in `dev` e chiusura del ticket con un commento.
6. **Merge su `main` solo a fine fase**, con una PR da `dev` a `main` e l'ok di Bogdan.

## Comandi
- Preparazione di una sessione nuova: `./setup.sh` (aggiungi `--blender` solo se serve Blender: scarica ~400 MB).
- Controllo dell'ambiente: `python3 -m content_engine doctor`.
- Montare una clip da una ricetta: `python3 -m content_engine render <ricetta.json>` → `out/<id>/<id>.mp4` (e `<id>.ass` con hook e sottotitoli). La Trascrizione si salva una volta per video (e per lingua forzata) in `work/transcripts/` ed è condivisa da shortlist e render. Sui video oltre i 30 minuti il render trascrive solo i suoi segmenti, con il modello migliore. Le righe `attenzione:` vanno lette (lingua incerta, sorgente muto).
- Test: `python3 -m pytest` (scarica una volta il modello Whisper `base`, ~140 MB).

## Procedura: dal video lungo alle clip
Finché non arriva il comando unico `remake` (ticket 10) si fa in tre passi.

1. **Shortlist**: `python3 -m content_engine shortlist <video, link YouTube o VOD Twitch> --diritti campagna|cliente|proprio [--id slug] [--lingua it]`.
   Con un link YouTube scarica una copia leggera (immagine bassa, audio pieno) in `work/sources/`; l'HD arriva al render, solo per i secondi scelti. **Dalle sessioni cloud YouTube blocca i download** (controllo anti-bot sui datacenter): il motore lo dice; in quel caso il video va scaricato dal PC o chiesto al cliente e passato come file. Non aggirare il blocco e non usare cookie di account.
   **Twitch**: il link della live (`twitch.tv/videos/<numero>`) o solo il numero. Solo live intere: il motore rifiuta i link delle clip, gli highlight e i video caricati. Copia a 160p per scegliere, HD a 1080p al render. La Shortlist misura anche i **tratti a quadretti** (bitrate sotto 1,6 Mbps, ADR 0004): li segna nel testo, nei campi `blocky` e `unmeasured` e con una banda rossa sulle anteprime. Quei secondi non vanno nei segmenti. Il render li ricontrolla secondo per secondo e rifiuta i segmenti che li toccano o che non riesce a misurare. Se ci cade il payoff, il momento si scarta. Una live di 2 ore e mezza si misura in circa 9 secondi.
   Scrive in `work/<id>/` `SHORTLIST.md`, un'anteprima `cand_NN.png` per candidato e `shortlist.json` (con le parole e i loro tempi, campo `words`). Leggi le righe `attenzione:`: se la lingua è incerta, rilancia con `--lingua` e poi metti la stessa lingua in `language` nelle ricette.
   Tempi su CPU (2 core, misurati il 27/11/2026 su live vere): 30 minuti in 132 s; **3 ore e 10 minuti in 762 s (12,7 minuti)**, picco di memoria 1,4 GB. Una seconda shortlist sullo stesso video riusa la trascrizione. Sopra i 30 minuti di video il modello `base` si sceglie da solo.
2. **Scelta**: leggi `SHORTLIST.md` e **guarda ogni `cand_NN.png`**. Il punteggio ordina, non decide: decidi tu leggendo il testo. Scegli **fino a 3** Momenti; **meglio zero clip che una clip debole**. Ogni Momento deve:
   - avere un payoff vero: una frase netta, un numero che sorprende, una storia con una svolta, una battuta, un'azione che si vede;
   - avere senso entro 2 secondi, senza bisogno di contesto;
   - non poggiare su promo, sponsor, letture di chat o tratti morti.
   Per podcast e interviste cerca opinioni forti, errori comuni, consigli concreti, confessioni. Per il gameplay valgono le regole di WastedClips: reazione visibile e payoff sullo schermo.
3. **Ricetta**: una per Momento, in `work/<id>/<id>_NN_slug.json` (mai nel repository: è materiale del cliente). Poi `python3 -m content_engine render <ricetta>` e guarda la clip prima di consegnarla.
   - `source`: il valore di "Sorgente" in `SHORTLIST.md`: il percorso assoluto del file, oppure il link (YouTube o Twitch).
   - `segments`: totale 15–45 s per il parlato, 8–18 s per il gameplay. Il primo segmento può durare 1–1,5 s sul passaggio più forte (anteprima), poi la storia dall'inizio, preparazione compresa. Taglia sulle parole (tempi in `shortlist.json`). **Tratti morti**: il silenzio si taglia sempre; il "senza parole" si taglia nel parlato, mentre nel gameplay guarda l'anteprima: se c'è azione, tienilo (l'accelerazione arriva con il ticket 07). Chiudi sulla frase finale forte.
   - `hook`: massimo 8 parole, una sola `*parola*` d'accento, **vero rispetto alla clip**; meglio se apre una domanda che la clip chiude.
   - `reframe` per podcast e interviste: `auto` (segue il volto; con due persone taglia su chi parla), `stack` (due persone una sopra l'altra, sinistra sopra). Lascia `center` (il default) per il gameplay, che il ticket 07 monterà con i layout dello Studio. Guarda sempre i fotogrammi: se il motore avvisa "nessun volto trovato", la clip è al centro.
   - Note e Domanda finale: il motore le monta dal ticket 07; fino ad allora scrivile nel messaggio di consegna (se le metti nella ricetta, il render avvisa che le ignora).

## Ricetta minima
```json
{"id": "cliente_01_slug", "source": "sorgente.mp4", "rights": "cliente",
 "segments": [[12.4, 13.6], [3.0, 14.2]], "hook": "LA FRASE CHE\nAPRE LA *CLIP*",
 "language": "it"}
```
- `id`: solo lettere, numeri, `_` e `-`.
- `rights` è obbligatorio: `campagna`, `cliente` o `proprio`. Senza, il motore si ferma.
- `source`: la Fonte. Un file (percorso assoluto, o relativo alla cartella della ricetta), un link YouTube o un VOD Twitch (link o numero; se esiste un file con quel nome, vale il file). Con un link il render scarica in HD solo i segmenti (uniti se vicini, riusati se già scaricati), con 2 s di margine (`render --margine 3` per cambiarlo, da 0 a 30). Vedi `docs/adr/0003`.
- `segments` in secondi del Sorgente; il primo può essere l'anteprima del momento più forte, preso anche da molto più avanti.
- `hook`: `\n` va a capo, `*parola*` è l'accento colorato.
- `language` solo se il rilevamento sbaglia o il motore avvisa "lingua incerta".
- `reframe`: `center` (default), `auto`, `stack`. I volti si cercano 5 volte al secondo con YuNet (`assets/models/`), su CPU: 20 s di video 720p in meno di 3 s. Il volto sta nel terzo superiore; se nel video è troppo in basso il render lo dice (riga `reframe:`).
- `transcript` (facoltativo): una Trascrizione già pronta (`{"language", "words": [[inizio, fine, parola], ...]}`), invece di trascrivere.
- Il formato è provvisorio: si fissa in un ADR quando arrivano gli stili dello Studio (ticket 07).
- Modello Whisper: `small` fino a 30 minuti di video, `base` oltre (2,6 volte più veloce: 10 minuti di live in 34 s contro 89 s). `CONTENT_ENGINE_WHISPER_MODEL` lo forza.

## GitHub da una sessione cloud
`gh` funziona solo con le API REST (GraphQL è bloccato): `gh issue create` e `gh pr create` non vanno. Usa i comandi in `docs/agents/issue-tracker.md`.

## Agent skills

### Issue tracker

Ticket e spec sono GitHub Issues di LiberaMutuo/content-engine, gestite via API REST con `gh api`. See `docs/agents/issue-tracker.md`.

### Triage labels

Etichette standard: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` e `docs/adr/` nella radice del repo. See `docs/agents/domain.md`.
