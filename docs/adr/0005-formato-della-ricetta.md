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
| `hook_upper` | `true` (`card`: `false`) | Tutto maiuscolo oppure frase normale (formato "storia"). La `card` è una frase normale, come nello Studio. |
| `hook_y` | px | Centro del box o della scheda. Di default dipende dal layout. |
| `captions` | `pop` (default), `karaoke`, `clean`, `boxed` | Stile dei sottotitoli parola per parola. |
| `cap_y` | px | Altezza dei sottotitoli. |
| `layout` | `center` (default), `auto`, `stack`, `split`, `facefirst`, `letter`, `full` | Parlato: `center`, `auto`, `stack` (ticket 04). Gioco + webcam: `split` (gioco sopra, webcam sotto), `facefirst` (webcam sopra, gioco sotto), `letter` (pannello gioco su fondo scuro, webcam facoltativa in un riquadro), `full` (gioco a tutto schermo con la webcam in un riquadro). Schermo: `screen` (ticket 16): la registrazione orizzontale dello schermo in un pannello 1080×608 su fondo scuro, con gli `zooms`; la faccia di Bogdan in un riquadro se c'è `face` o `pip`, nell'angolo della webcam, così copre quella piccola. Il Cancello guarda solo il pannello, con le durate del parlato. `reframe` resta come vecchio nome di `layout`. |
| `face` | `[x, y, l, a]` in frazioni del fotogramma | Il riquadro della webcam. Se manca, lo trova YuNet e il render lo scrive nelle righe `layout:`. In `letter` senza `pip` non serve. |
| `game_cx`, `zoom`, `game_eq` | `0.5`, `1.0`, nessuno | Centro orizzontale e ingrandimento del pannello gioco (al massimo ~1,1 sulle live a basso bitrate). Per le scene buie si può aggiungere solo un filtro `eq=...`. |
| `enhance` | `clean` | Deblock + denoise per le live a basso bitrate. |
| `seam` | `1010` (`facefirst`: `820`) | Dove si incontrano i due pannelli. |
| `letter_y`, `letter_h`, `pip` | `650`, `940`, nessuno | Pannello di `letter` (in `screen`: `600`, `608`) e riquadro webcam `{"size", "x", "y"}`. In `full` il riquadro c'è sempre. |
| `zooms` | nessuno | Solo in `screen`: `[{"at": 2.4, "box": [x, y, l, a]}, {"at": 4.8, "box": null}]`. Al secondo `at` della clip lo schermo va in 0,5 s sul riquadro `box` (frazioni dello schermo; si allarga alla forma del pannello, mai più di 4 volte); `null` torna a tutto lo schermo. Per il Cancello serve un cambio almeno ogni ~3 s: su uno schermo fermo, uno zoom ogni 2,4 s circa. Negli altri layout è un campo non usato. |
| `fps` | 30 o 60 | Di default 60 per i layout di gioco con sorgente a 50 fps o più, altrimenti 30. |
| `logo` | `{"file", "w", "y"}` | Logo della campagna (`file` relativo alla Ricetta). Largo 560 come nello Studio (`full`: 360, a destra). In `facefirst` va sotto l'hook. |
| `beats` | `{"punch": [[a, b]], "payoff": [t]}` | Punch-in sulle reazioni, istanti del payoff. Un beat sull'ultimo istante di un segmento non si vede: il render lo segnala come fuori dai segmenti. |
| `fx` | `punch`, `shake`, `flash`, `drift` | Effetti visivi sui beats. `drift` stringe piano il quadro (6% su tutta la clip). Un punch che attraversa un taglio ha un solo suono. |
| `sfx` | `none` (default), `light`, `meme`, `cinematic` | Pacchetti di effetti sonori **nostri**, sintetizzati dal motore. |
| `notes` | `[{"from", "to", "text", "y"}]` | Racconto nostro, in minuscolo. `\n` va a capo. |
| `ask` | `{"text", "secs"}` | Domanda finale a schermo prima della CTA (1,6 s di default). |
| `cta`, `cta_secs` | testo, `3.0` | Invito finale (facoltativo). |
| `cards` | `[{"at", "dur", "text", "sub", "y"}]` | Cartelli di salto temporale ("2 MINUTES LATER..."), di almeno 0,3 s. Hanno sempre il loro whoosh, come nello Studio. |
| `fixes` | `{"PAROLA": "SOSTITUTO" o "_"}` | Correzioni dei sottotitoli, censure. `_` toglie la parola. |
| `ad` | `false` | `true` mette "AD · PAID PARTNERSHIP" nei primi 3 secondi (`ad_y` per spostarla). In `full` la riga sale a 170 perché a 330 c'è l'hook (lo Studio lì non disegnava l'hook). Con un Profilo lo decide il Profilo (`paid`): un `ad` diverso è un errore. |
| `channel` | `{"name", "handle", "avatar"}` | Per lo stile `card`. Di default dal Profilo. |
| `profile` | nome o file `.json` | Il Profilo del cliente o del canale (ADR 0006): colori, font, logo, canale, CTA, lingua, campagna a pagamento, durate. I campi della Ricetta vincono, tranne `ad`. |
| `voice_focus`, `game_bed` | `true`, `0.4` | Voce in primo piano e volume del resto dell'audio sotto la voce. |
| `cover` | nessuna | `{"at": 4.2, "title": "IL TITOLO\nDELLA *COPERTINA*"}`: la copertina del reel. Il fotogramma al secondo `at` della clip, inquadrato come nella clip ma senza sottotitoli, hook e logo, con il titolo nel riquadro dell'hook del Profilo (font, accento, maiuscole come l'hook). `y` (facoltativo) è il centro del titolo; di default 1060 nei layout del parlato (sotto il volto, sopra la didascalia e fuori dai pulsanti di Instagram sul reel a schermo intero), sopra il gioco in `split` e `facefirst`. Il fotogramma va preso almeno 0,1 s prima della fine. Esce in `out/<id>/<id>.cover.jpg` (1080×1920) e `<id>.cover-3x4.jpg` (1080×1440, la parte che mostra la griglia di Instagram); il titolo sta sempre dentro quella parte. La Consegna le mette accanto al video, con il suo nome (`ore1300_<id>.copertina.jpg`, `.copertina-3x4.jpg`). |
| `voice` | `"focus"` | `"clean"`: la voce pulita (passa-alto, DeepFilterNet3, compressione leggera, ADR 0010), senza il sonoro originale sotto. Per le registrazioni di Bogdan; vince sul Profilo. |
| `language`, `transcript` | | Come prima. |

**Audio:**
- La voce passa dal modello `speech.rnnn`, poi da equalizzazione e compressione. Il resto dell'audio della live resta sotto, al volume di `game_bed`.
- Gli effetti sonori vanno su un bus che si abbassa quando c'è voce (sidechain). Il bus ascolta solo la voce, isolata dallo stesso modello, quindi un gioco rumoroso non copre il payoff.
- Il whoosh è più basso di ogni altro effetto del suo pacchetto anche come volume percepito: il massimo del loudness momentaneo (K-weighted, 400 ms), non solo il picco. Volumi: `light` whoosh 0,30; `meme` pop 1,0, whoosh 0,30, boom 0,85, ding 0,45; `cinematic` whoosh 0,22, riser 0,5, boom 0,75; whoosh dei cartelli 0,30. Rispetto allo Studio il whoosh è più basso (0,38 e 0,25) e il pop più alto (0,6): il pop è un clic cortissimo, che a parità di picco si sente meno del rumore.
- Durante un cartello l'audio della live si abbassa.
- Alla fine tutto va a -14 LUFS, come già oggi.
- Nessuna musica: il suono si aggiunge dall'app.

**Validazione:**
- Ogni campo è controllato all'apertura della Ricetta, con un messaggio in italiano.
- I campi che il motore non conosce compaiono come avviso (`campo della ricetta non usato`). Tra questi ci sono i campi solo dello Studio: `variants`, `hooks`, `words`, `campaign`, `overlay`.
- Un `null` vale come il default nei campi che di default sono vuoti o dipendono dal layout o dallo stile (`hook_upper`, `seam`, `fps`, `enhance`, `face`, `logo`, `ask`, `pip`). Negli altri campi è un errore.
- Le scelte che violano le regole di montaggio non fermano il render, ma diventano avvisi:
  - hook oltre 8 parole o con più di un accento;
  - parlato dentro un segmento accelerato;
  - payoff sopra una parola;
  - beat fuori dai segmenti;
  - `ad` senza diritti `campagna`.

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
- Restano fuori:
  - le varianti multiple;
  - la musica;
  - il master 4K;
  - il mosaico di confronto;
  - il layout `card` dello Studio (la scheda a tutta pagina), sostituito dall'hook `card` sopra qualunque layout.
- Il pacchetto `meme` dello Studio poteva pescare suoni del corso (di terzi); il motore usa solo i suoi cinque suoni sintetizzati. Sono identici a ogni esecuzione con la stessa versione di NumPy: se un giorno cambiano, basta alzare `sfx.VERSION`.
