# 0010: Voce pulita

**Data:** 04/12/2026 · **Stato:** accettata

## Contesto
Bogdan registra da sé i suoi reel: per ora con un microfono USB sul PC (Q9) e con l'iPhone, a breve con un DJI. Il rumore di fondo (ventola del PC, condizionatore, ronzio della corrente, fruscio del microfono) e il volume che cambia sono la prima cosa che fa sembrare un reel fatto in casa. Il motore aveva solo la catena dello Studio, pensata per il gameplay: la voce passa da RNNoise (`arnndn`) e poi si rimescola con il sonoro originale al 40% (`game_bed`). In un parlato registrato in camera quel 40% rimette dentro il rumore. La spec della Fase 2 (#26) chiede una catena prima del render, accesa dal Profilo o dalla Ricetta, scelta confrontando su CPU `afftdn` di ffmpeg e almeno un modello open. Nessun servizio esterno.

## Confronto
Prova su CPU (2 core). La voce è la fixture sintetica (espeak, italiano), con 1 s di stanza prima e dopo. Tre rumori sintetici:
- **ventola**: rumore rosa;
- **ronzio**: 50 Hz con le armoniche e un po' di rosa;
- **fruscio**: rumore bianco, come un microfono USB economico.

Rapporto voce/rumore di 10 dB e di 3 dB. Si misura:
- quanto scende il rumore nelle pause;
- quanto resta capibile la voce (STOI, da 0 a 1: più alto è meglio; il segnale rumoroso di partenza vale 0,96–0,98 a 10 dB e 0,89–0,95 a 3 dB);
- di quanto cambia il volume della voce;
- il tempo di CPU.

| Opzione | Rumore giù nelle pause (10 dB / 3 dB) | STOI (10 dB / 3 dB) | CPU per 1 s di audio |
|---|---|---|---|
| `afftdn` (nr 20, rumore seguito) | 1–6 dB / 0–5 dB | come il rumoroso | 0,01 s |
| `afftdn` con il rumore campionato nella prima pausa | 0–5 dB / 0–5 dB | come il rumoroso | 0,01 s |
| RNNoise `sh` (`arnndn`, il modello che il motore ha già) | 18–29 dB / 19–21 dB | 0,94–0,97 / 0,88–0,94 (peggiora) | 0,015 s |
| RNNoise `lq` (pensato per stanze rumorose) | 21–25 dB / 23–28 dB | 0,94–0,96 / 0,88–0,92 (peggiora) | 0,02 s |
| **DeepFilterNet3** (rete open, 48 kHz) | **37–47 dB / 46–54 dB** | **0,96–0,98 / 0,93–0,97** | 0,03 s |

Il volume della voce resta entro 2 dB con tutte le opzioni.

Altre misure:
- **ritardi**: `afftdn` sposta il suono di 25 ms e `arnndn` di 10 ms; DeepFilterNet3 come lo usiamo noi di meno di un campione;
- **SI-SDR**: con la voce di espeak non dice niente di utile (resta intorno a 9 dB per tutte le opzioni, anche senza pulizia) e non si usa per decidere.

## Decisione
- **`"voice": "clean"`**, nel Profilo o nella Ricetta (la Ricetta vince; `"voice": "focus"` torna alla catena di sempre).
- **La catena**:
  1. passa-alto a 80 Hz;
  2. **DeepFilterNet3**;
  3. compressione leggera (`acompressor`, soglia 0,1, rapporto 2,5);
  4. il render porta la clip a -14 LUFS con il picco sotto -1 dBTP, come sempre.

  Con la voce pulita si sente solo la voce: niente sonoro originale sotto. Gli effetti e i cartelli funzionano come prima.
- **Il rumore si abbassa di 30 dB, non si azzera** (`NOISE_FLOOR_DB`): resta un filo di stanza, così tra una parola e l'altra non c'è il vuoto artificiale.
- **Il modello**: DeepFilterNet3 v0.5.6 di Hendrik Schröter, licenza MIT o Apache-2.0. Il grafo ONNX viene da `soniqo/DeepFilterNet3-ONNX` su Hugging Face (MIT), fissato con il commit `63d8ba4` e lo sha256 dei due file. `./setup.sh` lo scarica una volta (~9 MB) nella cache di Hugging Face. Il render non va mai in rete: se il modello manca si ferma e dice di lanciare `./setup.sh`; se lo sha256 non torna si ferma. Gira con `onnxruntime`, che il motore ha già per faster-whisper.
- **Il resto è nostro** (`content_engine/voice.py`): STFT con finestra di Vorbis, caratteristiche normalizzate, maschera ERB, filtro profondo sui primi 96 bin, sintesi. Segue il contratto dell'export, che rifà libDF. Prova che è giusto:
  - il rumore scende di 40 dB;
  - la voce resta allineata al campione;
  - spostare le caratteristiche di 2 fotogrammi peggiora i numeri, quindi il grafo fa già da sé il suo sguardo in avanti.
- `afftdn` non basta: sui nostri rumori non arriva ai 10 dB richiesti. RNNoise toglie rumore ma rende la voce meno capibile quando il rumore è forte. Resta nella catena del gameplay ("focus").

## Conseguenze
- Il modello si sceglie misurando. L'ascolto si fa con Bogdan sulla prova vera (una sua registrazione dal microfono USB, prima e dopo): la voce di espeak non dice come suona una voce vera. Se la voce esce "lavorata", si alza il filo di stanza (meno di 30 dB) o si alleggerisce la compressione.
- Un costo in più per clip: 0,03 s di CPU per secondo di audio, più il caricamento del modello (meno di un secondo).
- Il modello `speech.rnnn` del motore è `somnolent-hogwash` di GregorR/rnnoise-models (confrontato riga per riga). Il README di quei modelli dice che non sono soggetti a copyright: annotato in `assets/models/README.md`.
- **Visto durante il confronto** (catena del gameplay, da guardare nella Fase 7): la voce passata da `arnndn` arriva 10 ms dopo il sonoro originale con cui si rimescola. Due copie sfasate di 10 ms possono dare un leggero effetto "tubo".
