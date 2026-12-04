# 0006: i Profili cliente e canale

**Data:** 28/11/2026 · **Stato:** accettata

## Contesto
Le clip di un cliente devono essere sempre riconoscibili: stessi colori, font, logo, CTA e hashtag. La scritta "AD · PAID PARTNERSHIP" va messa solo nelle campagne a pagamento. Nello Studio questi dati stanno in `streamers.json` (`campagna.paid`, `min_secs`, `max_secs`, `hashtags`, `cta`, `overlay`). Prima di questo ticket stavano invece in ogni Ricetta, ripetuti a mano.

## Decisione
- Un Profilo per cliente o canale: `profiles/<nome>.json`, con i suoi file (logo, avatar) in `profiles/<nome>/`. La Ricetta lo indica con `"profile": "<nome>"` (o con il percorso di un `.json`).
- Il motore cerca `profiles/` nella cartella della Ricetta e fino a tre cartelle sopra (una Ricetta in `work/<id>/` trova quella del progetto), poi nella cartella del motore. Così il Profilo di esempio si trova sempre.
- **Dove stanno i Profili veri** (deciso da Bogdan il 29/11/2026): nel repository privato `LiberaMutuo/content-engine-dati`, separato dal codice, così si conservano tra una sessione e l'altra e chi vede il codice non vede i clienti. Qui `.gitignore` tiene fuori tutto `profiles/` tranne l'esempio fittizio. I comandi si lanciano dalla cartella dei dati (CLAUDE.md, "Repository dei dati"). Logo e canale di un cliente si usano solo con il suo permesso.
- Campi (tutti facoltativi). Un campo sconosciuto è un errore, anche dentro `logo`, `channel` e `colors`: un errore di battitura in un Profilo rovinerebbe tutte le clip del cliente.

| Campo | Valori (default) | Cosa fa |
|---|---|---|
| `name` | testo | Chi è (per le persone; il motore usa il nome del file). |
| `language` | codice Whisper (`it`, `en`...) | Lingua dei sottotitoli, se la Ricetta non la dice. |
| `colors` | `{"accent": "#E62832", "highlight": "#C8FF2E", "box": "#FFD400"}` | `accent`: la parola d'accento dell'hook, l'anello dell'avatar, la parola dei sottotitoli `boxed`; contrasto di almeno 3 sul bianco del riquadro dell'hook. `highlight`: la parola evidenziata degli altri sottotitoli e dell'hook `kinetic`; un colore acceso, né quasi bianco (si confonde con i sottotitoli) né scuro (si confonde con il bordo nero). `box`: il riquadro della domanda finale e della CTA, la scritta dei cartelli; contrasto di almeno 3 con la scritta nera. |
| `font` | `Inter` | Famiglia dell'hook e dei sottotitoli: installata (`fc-list`) o in `assets/fonts` con la sua licenza. Il nome si scrive come vuole (`inter` va bene). I sottotitoli chiedono lo stesso carattere dell'hook (per esempio "Inter Black", "Anton"), mai un grassetto finto. I font variabili (un file per tutti i pesi, come il Montserrat di sistema) si rifiutano: uscirebbero sottilissimi; servono i file statici. |
| `logo` | `{"file", "w", "y"}` | Come nella Ricetta; `file` relativo al Profilo. |
| `channel` | `{"name", "handle", "avatar"}` | Il canale della scheda dell'hook `card`. |
| `cta` | testo | Invito finale; `\n` va a capo. |
| `hashtags` | `["#tag", "@account", "twitch.tv/canale"]` | Per il file TESTI della Consegna, senza spazi. `#ad` non si scrive: lo aggiunge la Consegna, solo se `paid`. |
| `paid` | `false` | Campagna a pagamento: scritta AD nei primi 3 secondi (e #ad nella Consegna). |
| `voice` | `"clean"` | La voce pulita per tutte le clip del Profilo (ADR 0010). Una Ricetta può tornare a `"focus"`. |
| `slots` | `["17:30", "20:00", "01:00"]` | Gli orari (ora italiana) in cui pubblicare le clip di una Consegna, in ordine. Di default quelli dello Studio per il pubblico USA di TikTok. |
| `min_secs`, `max_secs` | | Durata che il Cancello accetta; se ne manca una, vale 7 o 60 s (e la finestra deve restare possibile). Senza: 8–18 s per il gioco, 15–45 s per il parlato. |

- **La Ricetta vince sul Profilo** (`language`, `logo`, `channel`, `cta`): un campo scritto nella Ricetta, anche vuoto o `null` (`"cta": ""`, `"logo": null`: niente CTA, niente logo), è suo. Fa eccezione la scritta AD. Quella la decide solo il Profilo, perché è una regola delle piattaforme e della campagna, non della singola clip: se la Ricetta dice un `ad` diverso, il motore si ferma. Senza Profilo vale ancora `ad` della Ricetta (ADR 0005).
- Una `language` nel Profilo fissa la lingua della trascrizione: la Shortlist va lanciata con la stessa `--lingua`, altrimenti il render non riusa la sua trascrizione e rifà tutto.
- Il render scrive le durate del Profilo in `work/<id>/clip.json`, dove le legge il Cancello. `gate --min/--max` vincono ancora; un limite che nessuno dà vale 7 o 60 s, come nel Profilo.
- `python3 -m content_engine profile <nome>` controlla un Profilo e ne stampa il riassunto.

## Conseguenze
- Una Ricetta senza Profilo funziona come prima: colori e font di WastedClips, `ad` nella Ricetta.
- Cambiare un colore o la CTA di un cliente vuol dire cambiare un file solo.
- Uno slot di campagna finito (Studio, 21/11: Brett) si gestisce mettendo `"paid": false` nel Profilo: tutte le clip che lo indicano escono senza scritta AD, senza toccare le ricette (purché non dicano `ad`).
- Un font condensato (per esempio Anton) esce più piccolo di Inter alla stessa misura: va guardato sul Foglio di revisione.
- Il giallo dei cartelli di salto temporale diventa quello della CTA (#FFD400 invece di #FFD23F): a occhio è lo stesso.
