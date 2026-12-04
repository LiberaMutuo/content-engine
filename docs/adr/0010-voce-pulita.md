# 0010: Voce pulita

**Data:** 04/12/2026 · **Stato:** accettata; l'ascolto sulla prova vera di Bogdan può cambiare le soglie

## Contesto
Bogdan registra da sé i suoi reel: per ora con un microfono USB sul PC (Q9) e con l'iPhone, a breve con un DJI. Il rumore di fondo (ventola del PC, condizionatore, ronzio della corrente, fruscio del microfono) e il volume che cambia sono la prima cosa che fa sembrare un reel fatto in casa. Il motore aveva solo la catena dello Studio, pensata per il gameplay: la voce passa da RNNoise (`arnndn`) e poi si rimescola con il sonoro originale al 40% (`game_bed`). In un parlato registrato in camera quel 40% rimette dentro il rumore. La spec della Fase 2 (#26) chiede una catena prima del render, accesa dal Profilo o dalla Ricetta, scelta confrontando su CPU `afftdn` di ffmpeg e almeno un modello open. Nessun servizio esterno.

## Confronto
Lo rifà `python3 tools/confronto_voce.py`, su CPU (2 core). La voce è la fixture sintetica (espeak, italiano), con 1 s di stanza prima e dopo. Tre rumori sintetici, gli stessi dei test:
- **ventola**: rumore rosa;
- **ronzio**: 50 Hz e 150 Hz con un po' di rosa, come un microfono USB attaccato al PC;
- **fruscio**: rumore bianco, come un microfono economico.

Rapporto voce/rumore di 10 dB e di 3 dB. Per ogni opzione si misura:
- di quanto scende la stanza delle pause **rispetto alla voce**. Il volume assoluto non conta: la catena e il render rifanno il livello;
- quanto la voce resta simile a quella pulita nei tratti parlati (correlazione da 0 a 1, dopo aver tolto il ritardo del filtro);
- i secondi per ogni secondo di audio.

`afftdn` riceve il suo risultato migliore su una griglia di impostazioni (`nr` da 12 a 40, `nf` da -20 a -50): da solo non sa dov'è il rumore, e la soglia `nf` va scelta per ogni registrazione.

| Opzione | Stanza giù (10 dB / 3 dB) | Voce (10 dB / 3 dB) | Secondi per 1 s |
|---|---|---|---|
| `afftdn`, impostazione migliore per ogni rumore | ventola 39 / 20, ronzio 41 / 6, fruscio −1 / −1 dB | 0,88–0,92 / 0,79–0,87 | 0,01–0,02 |
| RNNoise `sh` (`arnndn`, il modello che il motore ha già) | 17–28 / 13–27 dB | 0,90–0,91 / 0,87–0,89 | 0,02 |
| DeepFilterNet3 da solo (dopo passa-alto e livello) | 33–52 / 37–54 dB | 0,94–0,95 / 0,92–0,93 | 0,03 |
| **la catena scelta** (sotto) | **26–45 / 25–36 dB** | **0,92–0,93 / 0,92–0,93** | 0,03–0,05 |

Altre misure:
- **Ritardi**: `afftdn` sposta il suono di 25 ms, `arnndn` di 10 ms, DeepFilterNet3 come lo usiamo noi di meno di un campione.
- **Ronzio**: DeepFilterNet3 da solo lascia passare i toni fissi (150 Hz). Per questo la catena li toglie prima, con filtri stretti sulle armoniche di 50 o 60 Hz trovate nello spettro medio. La voce, che si muove, non ha picchi fissi e passa.
- **Livello**: DeepFilterNet3 sente come rumore una voce troppo bassa. Con i picchi della voce a -32 dBFS (un microfono USB tenuto basso) ne toglieva 12 dB, a -42 dBFS 33 dB. La catena porta prima le sillabe forti a -18 dBFS, alzando al massimo di 30 dB; così un microfono 20 dB più basso esce uguale.
- **Non misurato**: il rimbombo di una stanza vuota. DeepFilterNet3 lo riduce poco: si risolve registrando più vicini al microfono o in una stanza arredata.

## Decisione
- **`"voice": "clean"`**, nel Profilo o nella Ricetta (la Ricetta vince; `"voice": "focus"` torna alla catena di sempre).
- **La catena**:
  1. passa-alto a 80 Hz, più i filtri stretti (4 Hz) sulle armoniche del ronzio, solo se il ronzio c'è;
  2. le sillabe forti (95° percentile dei tratti di 50 ms) a -18 dBFS;
  3. **DeepFilterNet3**;
  4. compressione leggera (`acompressor`, soglia -18 dBFS, rapporto 2,5: circa 3 dB sulle sillabe forti);
  5. il render porta la clip a -14 LUFS con il picco sotto -1 dBTP, come sempre.

  Con la voce pulita si sente solo la voce: niente sonoro originale sotto (`voice_focus` e `game_bed`, se scritti, finiscono tra i campi non usati). Gli effetti e i cartelli funzionano come prima.
- **Il rumore si abbassa di 30 dB, non si azzera** (`NOISE_FLOOR_DB`): resta un filo di stanza, così tra una parola e l'altra non c'è il vuoto artificiale.
- **Perché DeepFilterNet3**:
  - è l'unico che toglie tutti e tre i rumori senza impostazioni da scegliere per ogni registrazione;
  - è quello che lascia la voce più simile all'originale;
  - non sposta il suono nel tempo.

  `afftdn`, ben impostato, toglie bene la ventola e il ronzio, ma non il fruscio e va tarato registrazione per registrazione. RNNoise toglie la metà e, con il rumore forte, cambia di più la voce. Resta nella catena del gameplay ("focus").
- **Il modello**: DeepFilterNet3 v0.5.6 di Hendrik Schröter, codice e pesi sotto MIT o Apache-2.0 (il README del progetto dà la doppia licenza a tutto il repository, pesi compresi, senza parlare a parte dei dati di addestramento). Il grafo ONNX è un export di terzi: `soniqo/DeepFilterNet3-ONNX` su Hugging Face (MIT), che dichiara il checkpoint ufficiale con i suoi sha256 e una prova di parità con PyTorch. Lo fissiamo con il commit `63d8ba4` e lo sha256 dei due file.
- **Come si scarica**: `./setup.sh` lo scarica una volta (~9 MB) nella cache di Hugging Face. Il render non va mai in rete: se il modello manca si ferma e dice di lanciare `./setup.sh`; se lo sha256 non torna si ferma. Gira con `onnxruntime`, che il motore ha già per faster-whisper.
- **Il resto è nostro** (`content_engine/voice.py`): STFT con finestra di Vorbis, caratteristiche normalizzate, maschera ERB, filtro profondo sui primi 96 bin, sintesi. Segue il contratto dell'export, che rifà libDF. Non c'è una prova di parità con DeepFilterNet ufficiale, che vuole PyTorch. Le prove sono di comportamento:
  - il rumore scende di 33–54 dB;
  - la voce resta allineata al campione;
  - spostare le caratteristiche di 2 fotogrammi peggiora i numeri, quindi il grafo fa già da sé il suo sguardo in avanti.

## Conseguenze
- Il modello si sceglie misurando. L'ascolto si fa con Bogdan sulla prova vera (una sua registrazione dal microfono USB, prima e dopo): la voce di espeak non dice come suona una voce vera. Se la voce esce "lavorata", si alza il filo di stanza (meno di 30 dB) o si alleggerisce la compressione.
- Una sorgente stereo con i due canali in opposizione di fase si annulla quando la catena la porta a mono. Con il telefono o un microfono USB non succede.
- Un costo in più per clip: 0,03–0,06 s per secondo di audio, più il caricamento del modello (meno di un secondo).
- Il modello `speech.rnnn` del motore è `somnolent-hogwash` di GregorR/rnnoise-models (confrontato riga per riga). Il README di quei modelli dice che non sono soggetti a copyright: annotato in `assets/models/README.md`.
- **Visto durante il confronto** (catena del gameplay, da guardare nella Fase 7): la voce passata da `arnndn` arriva 10 ms dopo il sonoro originale con cui si rimescola. Due copie sfasate di 10 ms possono dare un leggero effetto "tubo".
