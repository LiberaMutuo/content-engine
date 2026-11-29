# 0008: Script e Cancello del copy

**Data:** 29/11/2026 · **Stato:** accettata

## Contesto
Con la Fase 2 Bogdan registra da sé i suoi reel (pubblico italiano, business online) e chiede testi "che sappiano vendere, niente AI slop". I testi li scrive Claude nella sessione (ADR 0002): il motore non deve scriverli, ma deve impedire che passi un testo debole, come il Cancello fa con le clip. Nel business online la fiducia è la cosa più rara: un testo che suona finto, o che promette soldi che nessuno può dimostrare, costa più di un reel non pubblicato.

## Decisione
- **Script** (`content_engine.script`): il testo di un reel, un file JSON con:
  - `id`, `profile` (facoltativo);
  - `format`: `parlato`, `movimento`, `schermo` o `dietro-le-quinte`;
  - `target_secs`: da 5 a 180;
  - `idea`: una frase sola. Non era nell'elenco dei campi della spec, ma serve alla regola "una sola idea": una cosa che non si scrive non si controlla;
  - `hooks`: tre versioni;
  - `beats`: i punti, `{"text", "improvise"}`. Con `improvise: true` il testo è una traccia e Bogdan va a braccio;
  - `cta`;
  - `claims`: ogni numero o fatto con la sua fonte, `{"text", "source"}`;
  - `caption`;
  - `comment`: la domanda del primo commento, finisce con `?`, la stessa regola di `scelta.json`.

  Un campo sbagliato o in più ferma tutto con un messaggio che dice cosa scrivere.
- **Cancello del copy** (`content_engine.copygate`, comando `copy-gate`): regole deterministiche, nessun modello. Valgono per ogni testo: caption, descrizioni, hook, parlato e primo commento.
  - **Frasi da AI**: la lista in `assets/copy/frasi_ai.txt`, una per riga, cercate come parole intere. Solo frasi che fuori dai testi da AI non si usano: "dive into" o "rivoluzionario" restano fuori, perché in una clip di GTA o in una storia vera sono parole normali.
  - **Contrasto da AI**: "non è solo X, è Y" ("it's not just X, it's Y"). Senza "solo", "soltanto" o "semplicemente" la frase passa: "non è lontano: è a 5 minuti" è italiano normale.
  - **Trattini e emoji**: più di 2 trattini lunghi (anche " – " con gli spazi; "45–70" è un intervallo); più di 3 emoji, contate come si vedono (una bandiera o una famiglia unita valgono una).
  - **Promesse di guadagno**, frase per frase, con una regola severa di proposito: un falso allarme costa una riscrittura, una promessa che passa costa la fiducia del pubblico. È promessa:
    - una cifra di denaro a periodo (al giorno, a settimana, al mese, all'anno; "mensili"), salvo quando la frase dice che è un prezzo o un risparmio ("costa", "abbonamento", "affitto", "pacchetto", "risparmi"...) e niente dice che si guadagna ("guadagni", "porti a casa", "arrivano a"...). "Con il mio corso guadagni 3.000€ al mese" è promessa anche se parla del corso. Anche i soldi dentro un gioco ("he earns 50k a week in gta") vengono fermati: la descrizione si riscrive senza la cifra;
    - una cifra guadagnata, con o senza periodo ("ho guadagnato 12.000€ in 30 giorni");
    - una cifra subito dopo un verbo di fare ("fai 5.000€", "made $10k", "faccio 3000 al mese"). "Fai un abbonamento da 49 €" e "fai 3 allenamenti a settimana" no: il verbo non sta davanti alla cifra, o non è denaro;
    - una garanzia attaccata a soldi o risultati, o in una frase con una cifra ("ti garantisco 1000 euro", "risultati garantiti", "10k in 30 giorni, ti garantisco"). "Consegna garantita", "qualità garantita, clienti felici" e uno sconto garantito passano;
    - cifre in lettere ("tremila euro", "uno stipendio a 4 cifre", "six figures"), reddito o entrate passive, soldi facili, "senza sforzo", "get rich".

    Il motivo dice come uscirne: se è un prezzo, scrivilo come prezzo.
  - **Chiamate all'azione**: solo le forme rivolte a chi guarda ("seguimi", "scrivimi X nei commenti", "salvalo", "condividilo", "clicca sul link", "link in bio"...). "Il motore salva la clip" o "condividi lo schermo" non contano. Anche "like e segui" e "segui per la parte 2" (ma "quale streamer segui per GTA 6?" è una domanda). Al massimo una per testo, nessuna nel primo commento, che è una domanda.
  - **Hook**, nelle caption e nelle descrizioni: la prima riga non è vuota e la sua prima frase sta nei 125 caratteri che si vedono prima di "altro". È la misura di IG; anche TikTok e YouTube tagliano lì vicino. Da ricontrollare se le piattaforme cambiano.
- **Sullo Script**, in più:
  - tre hook diversi, da 12 parole al massimo;
  - una sola idea: `idea` di una frase (le abbreviazioni come "es." non spezzano) e 25 parole al massimo, e non più di 6 battute;
  - qualcosa di concreto in idea, hook e battute: un numero, un esempio, oppure un nome, cioè una maiuscola a metà frase che non sia tutta maiuscola né "I'm";
  - ogni numero che afferma un fatto nelle `claims`, con la fonte. Un numero afferma un fatto quando ha un'unità (7 ore, 40%, 3.000 views) o vale 10 o più; gli orari (17:30) e i piccoli conteggi (3 errori, l'1 to 1) restano fuori. Il confronto è sul numero scritto: un "7" nelle claims vale per ogni 7 detto;
  - la durata letta a voce, cioè l'hook più lungo, le battute e la chiamata all'azione, entro ±20% di `target_secs`, sia troppo lungo sia troppo corto. Si contano a 2,5 parole al secondo (`--wps` per cambiarlo, tra 0,5 e 10) finché il Profilo di voce non dà quelle di Bogdan; un'elisione ("l'idea") è una parola.
- I motivi dicono dove sta il problema: `hook:`, `parlato:`, `caption:` o `descrizione:`, `primo commento:`. Il comando esce con `esito: ok` (codice 0) o `esito: scartato` con i motivi (codice 3); un file o un'opzione sbagliati danno `errore:` (codice 1).
- **Teleprompter** (`teleprompter`): l'hook scelto, le battute e la chiamata all'azione. A capo dove la voce si ferma (virgola o punto seguiti da uno spazio, così 3.000 e 17:30 restano interi); i pezzi lunghi in righe di lunghezza simile, 7 parole al massimo; `[A BRACCIO]` sulle battute da improvvisare.
- **remake**: descrizione e primo commento di `scelta.json` passano dal Cancello del copy prima del montaggio. Se non passano, la clip si ferma alla tappa `testi` con i motivi e non si monta.

## Conseguenze
- Un testo che il Cancello lascia passare non è per forza buono: le regole fermano i difetti che si riconoscono, il resto lo giudicano Claude e Bogdan. La lista delle frasi da AI cresce con l'uso.
- Le regole sono in italiano e in inglese: valgono anche per i canali faceless della Fase 3.
- La concretezza e l'idea unica valgono solo per gli Script: una caption o la descrizione di una clip di gioco spesso non hanno né numeri né nomi, e sono buone lo stesso.
- La soglia di 10 per un numero che afferma un fatto e le liste di parole (prezzo, guadagno, chiamate all'azione) sono scelte a occhio: si cambiano quando un testo buono viene bocciato o uno cattivo passa, con un test che lo ricordi.
- Le parole al secondo di Bogdan arrivano dal Profilo di voce (ticket 17). Fino ad allora la durata è una stima a 2,5.
