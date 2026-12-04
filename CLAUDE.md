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
- Montare una clip da una ricetta: `python3 -m content_engine render <ricetta.json>` → `out/<id>/<id>.mp4` (e `<id>.ass` con sottotitoli, Note, Domanda finale e hook kinetic; l'hook box o card è disegnato nel video). La Trascrizione si salva una volta per video (e per lingua forzata) in `work/transcripts/` ed è condivisa da shortlist e render. Sui video oltre i 30 minuti il render trascrive solo i suoi segmenti, con il modello migliore. Le righe `attenzione:` vanno lette (lingua incerta, sorgente muto).
- Dal video lungo alla Consegna: `python3 -m content_engine remake <fonte> --diritti <base> --profilo <nome>` (procedura sotto).
- Dal girato di Bogdan al reel: `python3 -m content_engine remake <file o cartella...> --girato --diritti proprio --profilo <nome> [--intercalari]` (procedura sotto, ADR 0009).
- Cancello di una clip montata: `python3 -m content_engine gate out/<id>/<id>.mp4` → `esito: ok` o `esito: scartata` con i motivi, più il Foglio di revisione `out/<id>/<id>.review.png` (vedi il passo 5 della procedura).
- Cancello del copy su uno Script o un testo: `python3 -m content_engine copy-gate <script.json | testo.txt> [--secs 30]` → `esito: ok` o `esito: scartato` con i motivi (ADR 0008). Teleprompter da uno Script: `python3 -m content_engine teleprompter <script.json> --hook 2 [--out file.txt]`.
- Controllo di un Profilo cliente o canale: `python3 -m content_engine profile <nome>` (file in `profiles/<nome>.json`, ADR 0006).
- Test: `python3 -m pytest` (scarica una volta i modelli Whisper `base` e `small`, ~600 MB).

## Procedura: remake, dal video lungo alla Consegna
Un comando, lanciato due volte (o tre, dopo il controllo a vista), sempre uguale:
`python3 -m content_engine remake <video, link YouTube o VOD Twitch> --diritti campagna|cliente|proprio --profilo <nome> [--id slug] [--lingua it]`.
- **Prima volta**: fa la Shortlist (passo 1) e si ferma. Tu scegli i Momenti (passo 2), scrivi le Ricette (passo 3) e `work/<id>/scelta.json` (passo 4).
- **Seconda volta**: monta le Ricette di `scelta.json` (solo quando cambia qualcosa da cui sono fatte: ricetta, Profilo, lingua, motore; `--rimonta` le rifà tutte), le passa dal Cancello (passo 5) e scrive la Consegna (passo 6).
- **Dopo il controllo a vista**: per ogni clip `"checked": "<codice>"` (tutto sì; il codice lo stampa remake per quella clip e cambia a ogni montaggio, così una clip rimontata va riguardata) o `"rejected": "motivo"`, poi rilancia: la Consegna si rifà senza rimontare. Si manda a Bogdan solo quando nessuna clip è "da controllare".
- Il Profilo è obbligatorio: per i canali di Bogdan e per le campagne serve un Profilo come per i clienti (ADR 0006). Una cartella `work/<id>/` è di una sola Fonte: per un'altra fonte con lo stesso nome usa `--id`.
I comandi `shortlist`, `render` e `gate` restano per lavorare un passo alla volta.

1. **Shortlist** (la fa `remake` la prima volta; da sola: `python3 -m content_engine shortlist <fonte> --diritti campagna|cliente|proprio [--id slug] [--lingua it]`).
   Con un link YouTube scarica una copia leggera (immagine bassa, audio pieno) in `work/sources/`; l'HD arriva al render, solo per i secondi scelti. **Dalle sessioni cloud YouTube blocca i download** (controllo anti-bot sui datacenter): il motore lo dice; in quel caso il video va scaricato dal PC o chiesto al cliente e passato come file. Non aggirare il blocco e non usare cookie di account.
   **Twitch**: il link della live (`twitch.tv/videos/<numero>`) o solo il numero. Solo live intere: il motore rifiuta i link delle clip, gli highlight e i video caricati. Copia a 160p per scegliere, HD a 1080p al render. La Shortlist misura anche i **tratti a quadretti** (bitrate sotto 1,6 Mbps, ADR 0004): li segna nel testo, nei campi `blocky` e `unmeasured` e con una banda rossa sulle anteprime. Quei secondi non vanno nei segmenti. Il render li ricontrolla secondo per secondo e rifiuta i segmenti che li toccano o che non riesce a misurare. Se ci cade il payoff, il momento si scarta. Una live di 2 ore e mezza si misura in circa 9 secondi.
   Scrive in `work/<id>/` `SHORTLIST.md`, un'anteprima `cand_NN.png` per candidato e `shortlist.json` (con le parole e i loro tempi, campo `words`). Leggi le righe `attenzione:`: se la lingua è incerta, rilancia `remake` con `--lingua` (rifà la Shortlist e la mette anche nelle ricette); con la `shortlist` da sola, metti poi la stessa lingua in `language` nelle ricette.
   Tempi su CPU (2 core, misurati il 27/11/2026 su live vere): 30 minuti in 132 s; **3 ore e 10 minuti in 762 s (12,7 minuti)**, picco di memoria 1,4 GB. Una seconda shortlist sullo stesso video riusa la trascrizione. Sopra i 30 minuti di video il modello `base` si sceglie da solo.
2. **Scelta**: leggi `SHORTLIST.md` e **guarda ogni `cand_NN.png`**. Il punteggio ordina, non decide: decidi tu leggendo il testo. Scegli **fino a 3** Momenti; **meglio zero clip che una clip debole**. Ogni Momento deve:
   - avere un payoff vero: una frase netta, un numero che sorprende, una storia con una svolta, una battuta, un'azione che si vede;
   - avere senso entro 2 secondi, senza bisogno di contesto;
   - non poggiare su promo, sponsor, letture di chat o tratti morti.
   Per podcast e interviste cerca opinioni forti, errori comuni, consigli concreti, confessioni. Per il gameplay valgono le regole di WastedClips: reazione visibile e payoff sullo schermo.
3. **Ricetta**: una per Momento, in `work/<id>/<id>_NN_slug.json` (mai nel repository: è materiale del cliente). Con `remake` non scrivere `source`, `rights`, `profile` e `language`: li mette lui dal comando. `source`, `rights` e `profile`, se li scrivi, devono essere uguali a quelli del comando, altrimenti la clip si scarta. Da sola: `python3 -m content_engine render <ricetta>`, poi il Cancello (passo 5).
   - `source` (solo per `render` a mano): il valore di "Sorgente" in `SHORTLIST.md`: il percorso assoluto del file, oppure il link (YouTube o Twitch).
   - `profile` (con `remake` lo mette il comando): il Profilo del cliente o del canale (`profiles/<nome>.json`, ADR 0006). Dà colori, font, logo, canale, CTA, lingua, durate del Cancello e la scritta AD solo se la campagna è a pagamento: con un Profilo non scrivere `ad`. Gli altri campi della ricetta vincono sul Profilo. Un cliente nuovo vuol dire un Profilo nuovo, sul modello di `profiles/esempio.json`; i Profili veri non vanno in questo repository ma in `content-engine-dati` (sotto). Se il Profilo fissa `language`, `remake` la usa anche per la Shortlist; con la `shortlist` da sola lanciala con la stessa `--lingua`.
   - `segments`: totale 15–45 s per il parlato, 8–18 s per il gameplay. Il primo segmento può durare 1–1,5 s sul passaggio più forte (anteprima), poi la storia dall'inizio, preparazione compresa. Taglia sulle parole (tempi in `shortlist.json`). **Tratti morti**: il silenzio si taglia sempre; il "senza parole" si taglia nel parlato. Nel gameplay, se c'è azione, accelera i tratti di passaggio con un terzo valore `[a, b, 1.4]` (di solito da 1,25 a 1,6; il motore accetta da 1,0 a 1,6 e avvisa se dentro c'è parlato). Chiudi sulla frase finale forte.
   - `hook`: massimo 8 parole, una sola `*parola*` d'accento, **vero rispetto alla clip**; meglio se apre una domanda che la clip chiude.
   - `layout`:
     - per podcast e interviste: `center` (il default), `auto` (segue il volto; con due persone taglia su chi parla) oppure `stack` (due persone una sopra l'altra, sinistra sopra). Se il motore avvisa "nessun volto trovato", la clip è al centro;
     - per il gioco con la webcam: `split` (gioco sopra, webcam sotto), `facefirst` (webcam sopra, gioco sotto), `letter` (pannello gioco su fondo scuro; `pip` per la webcam in un riquadro) oppure `full` (gioco a tutto schermo, webcam in un riquadro). `face` è il riquadro della webcam; se manca, il motore lo cerca e lo scrive nelle righe `layout:`;
     - per le registrazioni dello schermo (il motore al lavoro, i tutorial): `screen`, con `zooms: [{"at": secondo della clip, "box": [x, y, l, a]}]` sui punti da far leggere (`"box": null` torna a tutto lo schermo) e `face` se nella registrazione c'è la webcam. Su uno schermo fermo serve uno zoom ogni 2,4 s circa, o il Cancello lo boccia.
     Guarda sempre i fotogrammi.
   - Stili e testi (formato completo nell'ADR 0005):
     - `hook_style`: `box`, `card` (scheda con il canale: `channel`) oppure `kinetic`;
     - `captions`: `pop`, `karaoke`, `clean` oppure `boxed`;
     - `notes`: il nostro racconto, in minuscolo, in secondi della clip, vero e non una copia dei sottotitoli;
     - `ask`: domanda finale vera e specifica, mai "like e segui";
     - `cards`: salto temporale;
     - `beats` con `fx` (punch-in sulle reazioni, il payoff su un momento visivo) e `sfx` (`light`, `meme`, `cinematic`: suoni nostri, il whoosh più basso);
     - `fixes`: parolacce ed errori;
     - `cover`: `{"at": secondo della clip, "title": "IL *TITOLO*"}` (e, se serve, `"y"`: il centro del titolo) per la copertina del reel (1080×1920 e 1080×1440 per la griglia di Instagram, il titolo sempre dentro la parte che la griglia mostra). Scegli un fotogramma con il volto e l'espressione giusta, guardando il Foglio di revisione; il titolo è vero come l'hook, massimo 6 parole;
     - `voice`: `"clean"` per la voce pulita delle registrazioni di Bogdan (rumore di fondo giù di circa 30 dB, ADR 0010); di solito la accende il Profilo;
     - `logo`;
     - `ad: true` solo per le campagne a pagamento, e solo senza Profilo.
   - Una ricetta dello Studio si adatta così: scegli la variante e il suo hook; aggiungi l'inizio della sezione `src/` ai tempi di `segments` e `beats`; `overlay` diventa `logo`; `campaign.paid` diventa `ad`. Esempio: `brett_12_carroof` nell'ADR 0005 e nel ticket 07.
4. **Scelta per remake**: `work/<id>/scelta.json`, nell'ordine in cui le clip vanno pubblicate (la prima prende il primo orario del Profilo):
   ```json
   {"clips": [{"recipe": "<id>_01_slug.json", "category": "funny",
               "description": "la frase del post, vera e specifica", "comment": "la domanda del primo commento?"}],
    "discarded": [{"candidate": 2, "reason": "lettura della chat"}],
    "note": "streamer espressivo: la clip punta sulla sua reazione"}
   ```
   - `description`: la frase del post, meglio se chiude con una domanda (regola dello Studio); hashtag, `@account` e `#ad` (solo se la campagna è a pagamento) li aggiunge la Consegna dal Profilo.
   - `description` e `comment` passano dal Cancello del copy prima del montaggio (frasi da AI, promesse di guadagno, più di una chiamata all'azione, hook oltre i primi 125 caratteri): se non passano, la clip si ferma alla tappa `testi` con i motivi. Correggi il testo e rilancia.
   - `comment`: la domanda del primo commento, vera e specifica sulla clip (una scelta, un "quanto dureresti tu"), mai "like e segui"; finisce con `?`.
   - `discarded`: i Candidati della Shortlist che non hai scelto e perché: finiscono nel rapporto. `note`: quello che Bogdan deve sapere.
   - dopo il controllo a vista: `"checked": "3fa9c1"` (il codice che remake ha stampato per quella clip) sulle clip che vanno, `"rejected": "volto tagliato"` su quelle che no. Una clip scartata esce dalla Consegna e finisce nel rapporto con il motivo.
   - Zero clip buone vuol dire `"clips": []`: la Consegna ha solo il rapporto. Meglio zero clip che una clip debole.
5. **Cancello** (lo fa `remake` per ogni clip; da solo: `python3 -m content_engine gate out/<id>/<id>.mp4`).
   Controlla da solo:
   - formato 1080×1920 a 30 o 60 fps;
   - durata: quella del Profilo, altrimenti 8–18 s nei layout di gioco e 15–45 s nel parlato (`--min` e `--max` vincono);
   - il primo secondo cambia;
   - nessun tratto buio o fermo oltre 2 s;
   - un cambio d'immagine almeno ogni ~3 s (uno zoom lento su un'immagine ferma non conta);
   - sottotitoli presenti;
   - audio a -14 ± 1 LUFS, picco sotto -1 dBTP, nessun silenzio oltre 2 s.
   Nei layout di gioco guarda solo il Pannello gioco; in tutti i layout lascia fuori le righe dei testi (hook, sottotitoli, note, domanda, logo): un testo non nasconde mai un'immagine ferma o buia. Lo sa da `work/<id>/clip.json`, che scrive il render. Se manca (clip rinominata, spostata o montata prima del ticket 08) lo dice con una riga `attenzione:` e guarda tutto il quadro: rimonta la clip.
   Una clip senza parlato o da un sorgente muto viene sempre scartata (sottotitoli e audio).
   Scrive il Foglio di revisione `out/<id>/<id>.review.png` (esito e motivi, 10 fotogrammi, quelli subito dopo il payoff segnati PAYOFF, i tratti bocciati in rosso) e `<id>.gate.json`. Esce con `esito: ok` (codice 0) o `esito: scartata` e i motivi (codice 3). Una clip scartata non si consegna: correggi la ricetta e rimonta, al massimo 2 giri, poi si scarta.
   **Controllo a vista**, sempre, anche con esito ok: apri il Foglio di revisione e rispondi sì o no a
   - volto nel quadro (occhi dentro il pannello, mai tagliati);
   - hook leggibile;
   - logo che non copre l'azione;
   - payoff visibile sullo schermo (fotogrammi PAYOFF);
   - reazione che cambia nel corso della clip (non la stessa posa dall'inizio alla fine);
   - sottotitoli giusti.
   Basta un no e la clip si scarta, anche se il giorno finisce con zero clip (con `remake`: `"rejected"` e rilancia).
6. **Consegna** (la scrive `remake`) in `out/consegna/<id>/`:
   - le clip passate, rinominate con l'orario consigliato (`ore1730_<id>_01_slug.mp4`; orari dal Profilo, `slots`; di default quelli dello Studio per il pubblico USA), con le loro copertine se la Ricetta le chiede (`ore1730_<id>_01_slug.copertina.jpg` e `.copertina-3x4.jpg`);
   - `TESTI_<data>.txt`: per ogni clip orario, categoria, momento della fonte, descrizione con hashtag (e `#ad` se la campagna è a pagamento), primo commento e checklist;
   - `RAPPORTO.md`: fonte, clip consegnate, clip scartate con il motivo (testi, ricetta, montaggio, Cancello, a vista), Candidati non scelti, note;
   - `revisione/`: i Fogli di revisione di tutte le clip montate.
   Rileggi il rapporto e fai il controllo a vista (`checked` o `rejected`, poi rilancia). Quando il rapporto non ha più clip "da fare", manda a Bogdan le clip e il file TESTI con un messaggio di 3–4 righe in italiano. **Non pubblicare mai**: le pubblica Bogdan.

## Procedura: remake di un girato, dai pezzi registrati al reel
Il girato è quello che Bogdan registra da sé (parlato, in movimento, dietro le quinte): uno o più file in ordine, oppure una cartella (i video in ordine naturale: "2" prima di "10"). Arriva caricato in chat oppure dalla cartella collegata con l'app desktop di Claude: lì guarda i file con `device_list_dir` e copiali nella sessione con `device_stage_files` (finiscono in `/mnt/user-data/uploads/<cartella>/`). Il motore lavora su una copia e gli originali non si toccano (ADR 0009).
`python3 -m content_engine remake <file o cartella...> --girato --diritti proprio --profilo bogdan-iancu [--intercalari] [--id slug]`
1. **Prima passata**: unisce i file in `work/<id>/girato.mp4`, trascrive parola per parola (esitazioni e ripartenze comprese, `trascrizione.json`), fa il **Taglio** e si ferma. Scrive `TAGLIO.md`, `taglio.json` e la Ricetta proposta `work/<id>/<id>_01_reel.json`. Leggi le righe `attenzione:` (HDR, forma diversa, lingua incerta, durata fuori dal Profilo).
   Il Taglio toglie le pause oltre 0,45 s, le ripartenze (resta l'ultima versione) e le riprese lasciate a metà; gli intercalari (ehm, uhm) solo con `--intercalari`. Due frasi complete che cominciano uguali (un elenco, un contrasto) restano tutte e due.
2. **Controllo del Taglio**: leggi `TAGLIO.md` dall'inizio alla fine.
   - Ogni riga "tolta" deve essere davvero da togliere: una frase ripetuta apposta (una battuta detta due volte) il Taglio la prende per una ripartenza. Rimettila nei `segments`.
   - "Da guardare": una parola troppo lunga può nascondere una ripartenza che la trascrizione non ha scritto; un suono senza parole può essere una frase persa; una frase interrotta che resta va tolta o tenuta a mano; due frasi di fila che "cominciano uguali" possono essere la stessa frase ridetta con una correzione (togli la prima) o un contrasto voluto (tienile).
   - Se il taglio è più lungo del Profilo, dividilo in più Ricette (`<id>_02_slug.json`...), ognuna con la sua storia.
3. **Ricetta**: la voce pulita la accende il Profilo (`"voice": "clean"`); se il Profilo non lo fa, scrivila nella Ricetta. Per i reel di Instagram aggiungi la copertina (`cover`). Scrivi l'hook (vero, una sola `*parola*` d'accento; provalo con `copy-gate` su un file di testo) e, se serve, `beats`, `notes`, `ask`, `fixes`. I segmenti si correggono sui tempi di `TAGLIO.md` e `trascrizione.json`. Lascia `"transcript": "trascrizione.json"`: i sottotitoli devono dire le parole del Taglio. Una passata nuova non tocca mai la Ricetta: riscrive solo `TAGLIO.md`.
4. **scelta.json**, poi rilancia lo stesso comando: da qui è la procedura del remake (passi 4–6 sopra), nei layout del parlato. Non ci sono Candidati: `discarded` resta vuoto.
5. **Prova vera**: la prima volta con un girato nuovo di Bogdan guarda tutta la clip, non solo il Foglio di revisione: tagli troppo stretti o troppo larghi si sentono, non si vedono.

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
- `layout` (vecchio nome `reframe`): `center` (default), `auto`, `stack`, `split`, `facefirst`, `letter`, `full`, `screen`. I volti si cercano 5 volte al secondo con YuNet (`assets/models/`), su CPU: 20 s di video 720p in meno di 3 s. Nei layout del parlato il volto sta nel terzo superiore; se nel video è troppo in basso il render lo dice (riga `reframe:`). I layout di gioco e dello schermo escono a 60 fps se la sorgente è a 60.
- `transcript` (facoltativo): una Trascrizione già pronta (`{"language", "words": [[inizio, fine, parola], ...]}`), invece di trascrivere.
- Tutti gli altri campi (stili, testi, effetti, audio) sono nell'ADR 0005. I campi che il motore non conosce compaiono come `campo della ricetta non usato`: leggili, di solito è un nome sbagliato.
- Velocità di montaggio su CPU (2 core): una clip da 11 s a 60 fps in circa 40 s (preset x264 `medium`; i test usano `ultrafast` con `CONTENT_ENGINE_X264_PRESET`).
- Modello Whisper: `small` fino a 30 minuti di video, `base` oltre (2,6 volte più veloce: 10 minuti di live in 34 s contro 89 s). `CONTENT_ENGINE_WHISPER_MODEL` lo forza.

## Repository dei dati (`content-engine-dati`)
I Profili veri (Bogdan Iancu, Buzzcut, clienti), il Profilo di voce, la Libreria e i rapporti delle consegne stanno nel repository privato `LiberaMutuo/content-engine-dati`, mai qui.
- In una sessione nuova: agganciarlo con `add_repo` (owner `LiberaMutuo`, repo `content-engine-dati`, accesso `push`), clonarlo in `/home/claude/content-engine-dati` e registrarlo con `register_repo_root`.
- I lavori veri si fanno da lì, così i Profili in `profiles/` si trovano da soli: `cd /home/claude/content-engine-dati && PYTHONPATH=/home/claude/content-engine python3 -m content_engine <comando> ...`. `work/` e `out/` restano lì e sono ignorati da git.
- Dopo ogni consegna: `consegne/<AAAA-MM-GG>/` con rapporto, TESTI, fogli di revisione, ricette e `scelta.json`, poi commit e push su `main` (è un repository di dati, le sue regole sono nel suo `CLAUDE.md`). Mai video né audio.
- Brand (`docs/PIANO.md`, Fase 2): antracite `#121212`, bianco, verde lime `#C6FF00`; nei Profili il lime è evidenza e riquadro, l'accento sul riquadro bianco dell'hook è il verde scuro `#5A8C00`. Font Archivo Black, in `assets/fonts`.

## GitHub da una sessione cloud
`gh` funziona solo con le API REST (GraphQL è bloccato): `gh issue create` e `gh pr create` non vanno. Usa i comandi in `docs/agents/issue-tracker.md`.

## Agent skills

### Issue tracker

Ticket e spec sono GitHub Issues di LiberaMutuo/content-engine, gestite via API REST con `gh api`. See `docs/agents/issue-tracker.md`.

### Triage labels

Etichette standard: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` e `docs/adr/` nella radice del repo. See `docs/agents/domain.md`.
