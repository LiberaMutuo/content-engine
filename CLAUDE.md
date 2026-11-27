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
- Montare una clip da una ricetta: `python3 -m content_engine render <ricetta.json>` → `out/<id>/<id>.mp4` (e `<id>.ass` con hook e sottotitoli). La Trascrizione si salva in `work/<id>/transcript.json` e si riusa finché sorgente, modello e lingua sono gli stessi. Le righe `attenzione:` vanno lette (lingua incerta, sorgente muto).
- Test: `python3 -m pytest` (scarica una volta il modello Whisper `base`, ~140 MB).

## Ricetta minima
```json
{"id": "cliente_01_slug", "source": "sorgente.mp4", "rights": "cliente",
 "segments": [[12.4, 13.6], [3.0, 14.2]], "hook": "LA FRASE CHE\nAPRE LA *CLIP*",
 "language": "it"}
```
- `id`: solo lettere, numeri, `_` e `-`.
- `rights` è obbligatorio: `campagna`, `cliente` o `proprio`. Senza, il motore si ferma.
- `source`: la Fonte. Per ora solo un file, relativo alla cartella della ricetta (YouTube e Twitch arrivano con i ticket 05 e 06).
- `segments` in secondi del Sorgente; il primo può essere l'anteprima del momento più forte, preso anche da molto più avanti.
- `hook`: `\n` va a capo, `*parola*` è l'accento colorato.
- `language` solo se il rilevamento sbaglia o il motore avvisa "lingua incerta".
- `transcript` (facoltativo): una Trascrizione già pronta (`{"language", "words": [[inizio, fine, parola], ...]}`), invece di trascrivere.
- Il formato è provvisorio: si fissa in un ADR quando arrivano gli stili dello Studio (ticket 07).
- Modello Whisper: `small` di default; `CONTENT_ENGINE_WHISPER_MODEL=base` per le live lunghe.

## GitHub da una sessione cloud
`gh` funziona solo con le API REST (GraphQL è bloccato): `gh issue create` e `gh pr create` non vanno. Usa i comandi in `docs/agents/issue-tracker.md`.

## Agent skills

### Issue tracker

Ticket e spec sono GitHub Issues di LiberaMutuo/content-engine, gestite via API REST con `gh api`. See `docs/agents/issue-tracker.md`.

### Triage labels

Etichette standard: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` e `docs/adr/` nella radice del repo. See `docs/agents/domain.md`.
