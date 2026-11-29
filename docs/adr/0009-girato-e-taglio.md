# 0009: Girato e Taglio

**Data:** 29/11/2026 · **Stato:** accettata

## Contesto
Con la Fase 2 Bogdan registra da sé i suoi reel: studia lo Script, improvvisa qualche passaggio e, quando non è giornata, registra a pezzi. Sbaglia, si ferma, ricomincia. Il motore fino al ticket 12 sapeva solo tirare fuori Momenti da un video lungo (la Shortlist): non montava un girato breve togliendo pause e frasi ripetute. La spec della Fase 2 (#26) chiede una nuova Fonte "girato" per `remake` e, al posto della Shortlist, il Taglio ricavato dalla Trascrizione parola per parola.

Due prove sul motore di trascrizione hanno deciso il modo di trascrivere:
- Whisper, come lo usa la Shortlist, scrive un testo "pulito": una frase detta due volte la scrive una volta sola e allunga una parola sopra l'altra versione ("si" di 3,2 secondi). Dopo una frase interrotta a volte inventa il seguito, con parole di durata zero. Su una trascrizione così il Taglio non vede le ripartenze.
- Con il filtro VAD di faster-whisper, su un girato con quattro ripetizioni Whisper ha saltato 23 secondi di parlato. Senza VAD li ha scritti, ma con i tempi spostati di 1–2 secondi. Il suggerimento iniziale (`initial_prompt`) con esitazioni scritte rende la trascrizione fedele, ma faster-whisper lo usa solo per la prima finestra di 30 secondi.

## Decisione
- **Girato**: `remake <file o cartelle...> --girato`. Uno o più file in ordine, o una cartella: i suoi video in ordine naturale ("2" prima di "10"). Il motore lavora su una copia, `work/<id>/girato.mp4`: i file uniti in ordine, alla misura del primo (mai più grande di quanto serve a una clip verticale: 1080 di larghezza se è verticale, 1920 di altezza se è orizzontale), a 30 fps, con l'audio a 48 kHz. Un file di un'altra forma entra nel quadro con le bande nere e il motore lo dice. Un video HDR (l'iPhone registra in HLG) viene portato a SDR e il motore lo dice. Un file senza audio ferma tutto. Gli originali vengono solo letti.
- **Identità**: `work/<id>/girato.json` dice di quali file è fatta la copia (nomi e dimensioni, così un progetto spostato tiene il suo lavoro). Altri file con lo stesso `--id` sono un altro girato: il motore si ferma e chiede un altro `--id`, come per la Shortlist (ADR 0007). Una cartella di lavoro è o di un video lungo o di un girato.
- **Trascrizione parola per parola** (`transcribe_verbatim`, salvata in `work/<id>/trascrizione.json`): il VAD trova i tratti di parlato (separati da almeno 0,5 s di silenzio) e Whisper ascolta ogni tratto da solo, con un suggerimento iniziale pieno di esitazioni ("Ehm, allora, oggi vi... oggi vi mostro..."; in inglese lo stesso). Così una frase detta due volte è scritta due volte e nessuna parola cade nel silenzio attorno. Un tratto con suono ma senza parole torna come `unheard`: il Taglio lo toglie ma lo segnala, così una frase persa dalla trascrizione non sparisce in silenzio. La Ricetta proposta usa questa Trascrizione (`"transcript": "trascrizione.json"`), così i sottotitoli dicono le stesse parole del Taglio.
- **Taglio** (`content_engine.cut`), dalle parole e dai loro tempi:
  - **pause**: uno spazio tra parole oltre 0,45 s si taglia, lasciando 0,08 s d'aria prima della prima parola e 0,15 s dopo l'ultima;
  - **ripartenze**: un tratto che poco dopo (entro 30 s) viene detto di nuovo dall'inizio si toglie, e resta l'ultima versione. "Detto di nuovo" vuol dire: le prime 2 parole uguali, almeno 3 parole ripetute, al massimo 2 parole del primo tentativo che la ripresa non ripete (dove Bogdan si è inceppato). Vale anche a metà frase ("oggi vi mostro, oggi vi mostro come...") e su più frasi ("Ciao a tutti! Oggi vi mostro come..." e poi tutto da capo). Non è una ripartenza una frase completa che finisce in modo diverso ("e poi ho fatto la pizza. E poi ho fatto la pasta."): una frase del tentativo che si chiude con una parola che la ripresa non dice resta;
  - **riprese lasciate a metà**: una frase interrotta ("...") che ripete l'inizio di una frase completa detta poco prima si toglie: resta l'ultima completa;
  - **intercalari** (ehm, uhm e simili): restano, e si tolgono solo con `--intercalari`. Non contano mai nel riconoscere una ripartenza.

  Ripetere una frase apposta (una battuta detta due volte di fila) per il Taglio è una ripartenza: lo vede Claude su `TAGLIO.md` e la rimette.
- **Da guardare**: il Taglio segnala una parola che dura più di 1,2 s (dentro può esserci parlato non scritto), una parola senza durata (forse inventata), una frase interrotta che resta e i suoni senza parole.
- **Prima passata** di `remake --girato`: copia, Trascrizione, Taglio. Scrive `TAGLIO.md` (il girato nell'ordine, con le parti tenute e tolte, il motivo e i tempi, poi i segmenti), `taglio.json` (gli stessi dati) e la Ricetta proposta `<id>_01_reel.json` (segmenti, hook vuoto, layout `auto`), poi si ferma. La Ricetta proposta non si sovrascrive mai: una passata nuova riscrive `TAGLIO.md` e lascia la Ricetta com'è. Se il taglio esce fuori dalle durate del Profilo, il motore lo dice.
- **Seconda passata**: con `scelta.json` è il `remake` di sempre (montaggio, Cancello, Consegna) nei layout del parlato.

## Conseguenze
- Il girato costa una codifica in più (la copia, preset `veryfast`, CRF 16) e una trascrizione con `beam_size` 5, tratto per tratto: su un girato di 46 s, 17 s di CPU. Per girati di pochi minuti va bene.
- Le soglie sono un punto di partenza scelto su voci sintetiche: la prova vera con un girato di Bogdan può cambiarle. Il Taglio propone e Claude corregge: il motore non decide mai da solo che una frase è sbagliata senza scriverlo in `TAGLIO.md`.
- La CTA finale del Profilo copre gli ultimi 3 secondi della clip e lì i sottotitoli si fermano. In un reel parlato l'ultima frase è spesso la più forte: da guardare nel ticket del primo reel (18).
