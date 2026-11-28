# 0006: i Profili cliente e canale

**Data:** 28/11/2026 · **Stato:** accettata

## Contesto
Le clip di un cliente devono essere sempre riconoscibili: stessi colori, font, logo, CTA e hashtag. La scritta "AD · PAID PARTNERSHIP" va messa solo nelle campagne a pagamento. Nello Studio questi dati stanno in `streamers.json` (`campagna.paid`, `min_secs`, `max_secs`, `hashtags`, `cta`, `overlay`). Prima di questo ticket stavano invece in ogni Ricetta, ripetuti a mano.

## Decisione
- Un Profilo per cliente o canale: `profiles/<nome>.json`, con i suoi file (logo, avatar) in `profiles/<nome>/`. La Ricetta lo indica con `"profile": "<nome>"` (o con il percorso di un `.json`).
- Il motore cerca `profiles/` nella cartella della Ricetta e in quelle sopra, poi nella cartella del motore. Così il Profilo di esempio si trova sempre.
- I Profili veri **si salvano nel repository** (privato). Le sessioni cloud non conservano nulla fuori dal repo, e lo Studio fa lo stesso con gli overlay delle campagne. Logo e canale di un cliente si usano solo con il suo permesso.
- Campi (tutti facoltativi; un campo sconosciuto è un errore, perché un errore di battitura in un Profilo rovinerebbe tutte le clip del cliente):

| Campo | Valori (default) | Cosa fa |
|---|---|---|
| `name` | testo | Chi è (per le persone; il motore usa il nome del file). |
| `language` | codice Whisper (`it`, `en`...) | Lingua dei sottotitoli, se la Ricetta non la dice. |
| `colors` | `{"accent": "#E62832", "highlight": "#C8FF2E"}` | `accent`: la parola d'accento dell'hook, l'anello dell'avatar, la parola dei sottotitoli `boxed`. Deve avere un contrasto di almeno 3 sul bianco del riquadro dell'hook. `highlight`: la parola evidenziata degli altri sottotitoli e dell'hook `kinetic`. |
| `font` | `Inter` | Famiglia dell'hook e dei sottotitoli: installata (`fc-list`) o in `assets/fonts` con la sua licenza. |
| `logo` | `{"file", "w", "y"}` | Come nella Ricetta; `file` relativo al Profilo. |
| `channel` | `{"name", "handle", "avatar"}` | Il canale della scheda dell'hook `card`. |
| `cta` | testo | Invito finale; `\n` va a capo. |
| `hashtags` | `["#tag", "@account"]` | Per il file TESTI della Consegna. |
| `paid` | `false` | Campagna a pagamento: scritta AD nei primi 3 secondi (e #ad nella Consegna). |
| `min_secs`, `max_secs` | | Durata che il Cancello accetta. Senza: 8–18 s per il gioco, 15–45 s per il parlato. |

- **La Ricetta vince sul Profilo** (`language`, `logo`, `channel`, `cta`), tranne la scritta AD. Quella la decide solo il Profilo, perché è una regola delle piattaforme e della campagna, non della singola clip: se la Ricetta dice un `ad` diverso, il motore si ferma.
- Il render scrive le durate del Profilo in `work/<id>/clip.json`, dove le legge il Cancello; `gate --min/--max` vincono ancora.
- `python3 -m content_engine profile <nome>` controlla un Profilo e ne stampa il riassunto.

## Conseguenze
- Una Ricetta senza Profilo funziona come prima: colori e font di WastedClips, `ad` nella Ricetta.
- Cambiare un colore o la CTA di un cliente vuol dire cambiare un file solo.
- Uno slot di campagna finito (Studio, 21/11: Brett) si gestisce mettendo `"paid": false` nel Profilo: tutte le clip che lo indicano escono senza scritta AD, senza toccare le ricette (purché non dicano `ad`).
- Un font condensato (per esempio Anton) esce più piccolo di Inter alla stessa misura: va guardato sul Foglio di revisione.
