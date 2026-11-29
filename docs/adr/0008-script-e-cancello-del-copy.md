# 0008: Script e Cancello del copy

**Data:** 29/11/2026 · **Stato:** accettata

## Contesto
Con la Fase 2 Bogdan registra da sé i suoi reel (pubblico italiano, business online) e chiede testi "che sappiano vendere, niente AI slop". I testi li scrive Claude nella sessione (ADR 0002): il motore non deve scriverli, ma deve impedire che passi un testo debole, come il Cancello fa con le clip. Nel business online la fiducia è la cosa più rara: un testo che suona finto, o che promette soldi che nessuno può dimostrare, costa più di un reel non pubblicato.

## Decisione
- **Script** (`content_engine.copygate.load_script`): il testo di un reel, un file JSON con:
  - `id`, `profile` (facoltativo);
  - `format`: `parlato`, `movimento`, `schermo` o `dietro-le-quinte`;
  - `target_secs`: da 5 a 180;
  - `idea`: una frase sola;
  - `hooks`: tre versioni;
  - `beats`: i punti, `{"text", "improvise"}`; con `improvise: true` il testo è una traccia e Bogdan va a braccio;
  - `cta`;
  - `claims`: ogni numero o fatto con la sua fonte, `{"text", "source"}`;
  - `caption` e `comment` (la domanda del primo commento, finisce con `?`).

  Un campo sbagliato o in più ferma tutto con un messaggio che dice cosa scrivere.
- **Cancello del copy** (`copy-gate`): regole deterministiche, nessun modello. Su ogni testo:
  - frasi da AI: la lista in `assets/copy/frasi_ai.txt`, una per riga, parole intere, da allungare quando un testo suona finto;
  - il contrasto "non è X, è Y" ("it's not X, it's Y");
  - più di 2 trattini lunghi e più di 3 emoji;
  - promesse di guadagno: cifre con "al mese" o "a settimana", "garantito", "reddito passivo", "soldi facili", "senza sforzo";
  - più di una chiamata all'azione;
  - in caption e descrizioni, l'hook nella prima riga entro 125 caratteri (quelli che IG mostra prima di "altro": da ricontrollare se IG cambia).

  Sullo Script, in più:
  - tre hook diversi, da 12 parole al massimo;
  - una sola idea: `idea` di una frase e 25 parole, al massimo 6 battute;
  - qualcosa di concreto (un numero, un nome, un esempio);
  - ogni numero detto presente nelle `claims`, con la fonte;
  - la durata letta a voce (l'hook più lungo, le battute e la chiamata all'azione, a 2,5 parole al secondo finché il Profilo di voce non dà quelle di Bogdan) entro ±20% di `target_secs`.
- Il comando esce con `esito: ok` (codice 0) o `esito: scartato` con i motivi (codice 3), come il Cancello video.
- **Teleprompter** (`teleprompter`): l'hook scelto, le battute e la chiamata all'azione, spezzati dove la voce si ferma (virgole, punti) in righe da 7 parole al massimo, con `[A BRACCIO]` sulle battute da improvvisare.
- **remake**: descrizione e primo commento di `scelta.json` passano dal Cancello del copy prima del montaggio. Se non passano, la clip si ferma alla tappa `testi` con i motivi e non si monta.

## Conseguenze
- Un testo che il Cancello lascia passare non è per forza buono: le regole fermano i difetti che si riconoscono, il resto lo giudicano Claude e Bogdan. La lista delle frasi da AI cresce con l'uso.
- Le regole sono in italiano e in inglese: valgono anche per i canali faceless della Fase 3.
- La concretezza riconosce i nomi da una maiuscola a metà frase: un testo tutto in minuscolo deve avere un numero o un esempio.
- Le parole al secondo di Bogdan arrivano dal Profilo di voce (ticket 17). Fino ad allora la durata è una stima a 2,5.
