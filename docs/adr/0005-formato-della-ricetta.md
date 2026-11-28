# 0005: il formato della Ricetta

**Data:** 28/11/2026 · **Stato:** accettata

## Contesto
Fino al ticket 06 la Ricetta conteneva solo sorgente, diritti, segmenti, hook, lingua e ritaglio. Con il ticket 07 il motore impara gli stili dello Studio (`studio.py`): layout gioco + webcam, tre stili di hook, didascalie, Note, Domanda finale, cartelli, punch-in, effetti sonori nostri, segmenti accelerati e voce in primo piano. La spec chiede di partire dal formato dello Studio e di fissarlo qui.

Lo Studio ha due livelli: la ricetta descrive il momento, e ogni variante (`variants`) sceglie uno stile e un hook dentro `hooks`. Nel motore una Ricetta è una Clip: due versioni diverse dello stesso momento sono due Ricette.

## Decisione
Una Ricetta è un oggetto JSON piatto. I nomi sono quelli dello Studio quando esistono, così una ricetta dello Studio si adatta quasi copiandola.

**Obbligatori:**
- `id`
- `source`
- `rights`
- `segments`: `[inizio, fine]` oppure `[inizio, fine, velocità]`. La velocità va da 1,0 a 1,6 e serve ai tratti senza parlato; sopra 1,6 la voce suona falsa. I tempi sono in secondi del Sorgente.

**Tempi:**
- `beats` usa i secondi del **Sorgente**, come nello Studio. Il motore li riporta sulla Clip tenendo conto di tagli e velocità.
- `notes`, `ask`, `cards` usano i secondi della **Clip finita**.

| Campo | Valori (default) | Cosa fa |
|---|---|---|
| `hook` | testo | In alto da 0 s fino alla Domanda o alla CTA. Massimo 8 parole, una `*parola*` d'accento, emoji ammesse, `\n` va a capo. |
| `hook_style` | `box` (default), `card`, `kinetic` | `box`: riquadro bianco. `card`: scheda con avatar e nome del canale (`channel`). `kinetic`: parole che entrano una per una e poi si rimpiccioliscono in alto a sinistra. |
| `hook_upper` | `true` | `false` per una frase normale (formato "storia"). |
| `hook_y` | px | Centro del box o della scheda. Di default dipende dal layout. |
| `captions` | `pop` (default), `karaoke`, `clean`, `boxed` | Stile dei sottotitoli parola per parola. |
| `cap_y` | px | Altezza dei sottotitoli. |
| `layout` | `center` (default), `auto`, `stack`, `split`, `letter`, `full` | Parlato: `center`, `auto`, `stack` (ADR del ticket 04). Gioco + webcam: `split` (gioco sopra, webcam sotto), `letter` (pannello gioco su fondo scuro, webcam facoltativa in un riquadro), `full` (gioco a tutto schermo con la webcam in un riquadro). `reframe` resta come vecchio nome di `layout`. |
| `face` | `[x, y, l, a]` in frazioni del fotogramma | Il riquadro della webcam. Se manca, lo trova YuNet e il render lo scrive nelle righe `layout:`. |
| `game_cx`, `zoom`, `game_eq` | `0.5`, `1.0`, nessuno | Centro orizzontale e ingrandimento del pannello gioco (al massimo ~1,1 sulle live a basso bitrate); filtro `eq` per le scene buie. |
| `enhance` | `clean` | Deblock + denoise per le live a basso bitrate. |
| `seam` | `1010` | Altezza del pannello gioco in `split`. |
| `letter_y`, `letter_h`, `pip` | `650`, `940`, nessuno | Pannello di `letter` e riquadro webcam `{"size", "x", "y"}`. In `full` il riquadro c'è sempre. |
| `fps` | 30 o 60 | Di default 60 per i layout di gioco con sorgente a 50 fps o più, altrimenti 30. |
| `logo` | `{"file", "w", "y"}` | Logo della campagna (`file` relativo alla Ricetta). |
| `beats` | `{"punch": [[a, b]], "payoff": [t]}` | Punch-in sulle reazioni, istanti del payoff. |
| `fx` | `punch`, `shake`, `flash`, `drift` | Effetti visivi sui beats. |
| `sfx` | `none` (default), `light`, `meme`, `cinematic` | Pacchetti di effetti sonori **nostri**, sintetizzati dal motore. |
| `notes` | `[{"from", "to", "text", "y"}]` | Racconto nostro, in minuscolo. `\n` va a capo. |
| `ask` | `{"text", "secs"}` | Domanda finale a schermo prima della CTA (1,6 s di default). |
| `cta`, `cta_secs` | testo, `2.5` | Invito finale (facoltativo). |
| `cards` | `[{"at", "dur", "text", "sub"}]` | Cartelli di salto temporale ("2 MINUTES LATER..."). |
| `fixes` | `{"PAROLA": "SOSTITUTO" o "_"}` | Correzioni dei sottotitoli, censure. `_` toglie la parola. |
| `ad` | `false` | `true` mette "AD · PAID PARTNERSHIP" nei primi 3 secondi (`ad_y` per spostarla). |
| `channel` | `{"name", "handle", "avatar"}` | Per lo stile `card`. Con il ticket 09 arriverà dal Profilo. |
| `voice_focus`, `game_bed` | `true`, `0.4` | Voce in primo piano e volume del resto dell'audio sotto la voce. |
| `language`, `transcript` | | Come prima. |

**Audio:**
- La voce passa dal modello `speech.rnnn`, poi da equalizzazione e compressione. Il resto dell'audio della live resta sotto, al volume di `game_bed`.
- Gli effetti sonori vanno su un bus che si abbassa quando c'è voce (sidechain).
- Il whoosh suona più basso degli altri effetti.
- Durante un cartello l'audio della live si abbassa.
- Alla fine tutto va a -14 LUFS, come già oggi.
- Nessuna musica: il suono si aggiunge dall'app.

**Validazione:**
- Ogni campo è controllato all'apertura della Ricetta, con un messaggio in italiano.
- I campi che il motore non conosce compaiono come avviso (`campo della ricetta non usato`). Tra questi ci sono i campi solo dello Studio: `variants`, `hooks`, `words`, `campaign`, `overlay`.

## Esempio
`brett_12_carroof` dello Studio (22/11), adattata. La sezione `src/` partiva da 3880 s della live 2936461433, quindi a ogni tempo di `segments` e `beats` si aggiunge 3880:

```json
{"id": "brett_12_carroof", "source": "https://www.twitch.tv/videos/2936461433", "rights": "campagna",
 "language": "en",
 "segments": [[3902.7, 3904.1], [3895.55, 3897.5], [3899.6, 3904.8], [3914.1, 3915.8], [3922.45, 3923.35]],
 "hook": "SHE SAID PUT THE CAR ON THE *ROOF* 💀", "layout": "split", "face": [0.0, 0.056, 0.15, 0.224],
 "game_cx": 0.587, "logo": {"file": "brett_overlay.png", "w": 380, "y": 176}, "captions": "boxed", "cap_y": 1250,
 "sfx": "meme", "fx": ["punch"], "beats": {"punch": [[3896.0, 3896.9], [3922.6, 3923.3]], "payoff": [3903.4]},
 "notes": [{"from": 3.4, "to": 6.9, "text": "he's on the excavator,\nshe's giving the orders", "y": 540}],
 "ad": true}
```

Montata dal motore e da una copia dello Studio, la clip ha lo stesso aspetto: 11,2 s a 60 fps, stessi pannelli, hook, logo, riga AD, nota e sottotitoli. Le uniche differenze stanno nel modo di dividere qualche riga di sottotitoli, perché il motore non mette in una stessa riga parole che stanno ai due lati di un taglio. Il confronto è nel ticket 07.

## Conseguenze
- Una ricetta dello Studio si adatta così:
  - si scelgono la variante e il suo hook;
  - si spostano i tempi dei `segments` e dei `beats` dal file `src/` alla live, aggiungendo l'inizio della sezione;
  - `overlay`, `overlay_w` e `overlay_y` diventano `logo`, e `campaign.paid` diventa `ad`.
- I valori di default dei layout sono quelli dello Studio. Le posizioni (`hook_y`, `cap_y`, il `y` delle note) restano numeri in pixel su 1080×1920, come nello Studio.
- Le varianti multiple, la musica, il master 4K e il mosaico di confronto dello Studio restano fuori.
