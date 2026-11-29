# 0007: remake in due passate, con la scelta di Claude in mezzo

**Data:** 28/11/2026 · **Stato:** accettata

## Contesto
Dalla Fonte alla Consegna servivano tre comandi (shortlist, render, gate) più il lavoro a mano: rinominare le clip con l'orario, scrivere il file TESTI e il rapporto, come nello Studio (passi 8 e 9 della sua procedura). In mezzo c'è un passo che il motore non può fare: Claude nella sessione sceglie i Momenti e scrive le Ricette (ADR 0002, niente LLM a pagamento). Dopo il Cancello c'è un secondo passo umano: il controllo a vista sul Foglio di revisione.

## Decisione
- Un comando, `remake <fonte> --diritti <base> --profilo <nome>`, che si lancia più volte uguale. Il Profilo è obbligatorio: è lui che decide `#ad` nei testi e la scritta AD nel video, e i due devono andare insieme. Cosa fa lo decide lo stato di `work/<id>/`:
  - senza `scelta.json`: fa la Shortlist (o riusa quella che c'è, se è della stessa lingua) e si ferma, dicendo cosa fare;
  - con `scelta.json`: monta le Ricette scelte, le passa dal Cancello e scrive la Consegna.
- **`work/<id>/scelta.json`** è il passaggio di mano da Claude al motore:
  - `clips`: le Ricette nell'ordine di pubblicazione (nomi di file nella stessa cartella, ognuno una volta), ognuna con `description` (la frase del post), `comment` (la domanda del primo commento, che finisce con `?`), `category` e, dopo il controllo a vista, `checked` (il codice della versione guardata: tutto sì) o `rejected` con il motivo;
  - `discarded`: i Candidati non scelti, con il motivo;
  - `note`.
  I testi creativi li scrive Claude; hashtag, `@account` e `#ad` li aggiunge la Consegna dal Profilo, così `#ad` non dipende da chi scrive.
- `source`, `rights`, `profile` e `language` delle Ricette arrivano dal comando (`load_recipe(path, defaults)`). Una Ricetta con diritti, Profilo o Fonte diversi da quelli del comando si scarta con il motivo: un lavoro ha una sola Fonte, una sola base dei diritti e un solo cliente. Profilo e Fonte si confrontano risolti (nome o percorso del file vanno bene uguali). Due Ricette con lo stesso id: la seconda si scarta.
- `work/<id>/` è di una sola Fonte: se `shortlist.json` dice un'altra fonte o altri diritti, remake si ferma e chiede un altro `--id`. Un file con lo stesso nome (e la stessa misura, se il vecchio c'è ancora) è la stessa Fonte: il progetto si può spostare o copiare.
- Una clip già montata non si rimonta se non è cambiato niente di quello da cui è fatta: ricetta, Profilo, Fonte, lingua, margine e codice del motore (un'impronta in `work/<id ricetta>/remake.json`, con gli avvisi del render). `--rimonta` la rifà. Così la terza passata, dopo il controllo a vista, costa pochi secondi.
- Ogni clip che non arriva alla Consegna ha una tappa e un motivo: `testi` (il Cancello del copy su descrizione e primo commento, ADR 0008), `ricetta`, `montaggio` (anche un segmento a quadretti o oltre la fine), `Cancello` (i motivi del Cancello) o `a vista`. Un errore su una clip non ferma le altre.
- **Consegna** in `out/consegna/<id>/`, rifatta da capo a ogni passata (si tolgono solo i file che scrive lei):
  - `ore<HHMM>_<id ricetta>.mp4`: le clip passate, con gli orari del Profilo (`slots`); un orario più presto del precedente è il giorno dopo (01:00 dopo 20:00), e le clip in più degli orari vanno nei giorni seguenti;
  - `TESTI_<data>.txt`: orario, categoria, momento della fonte, descrizione con hashtag (e `#ad` solo se `paid`), primo commento e checklist (Contenuto brandizzato, #ad e link alla campagna se a pagamento; primo commento fissato e risposte nella prima ora sempre);
  - `RAPPORTO.md`, con il controllo a vista "fatto" o "da fare" per ogni clip consegnata. È "fatto" solo se `checked` ha il codice della versione montata ora (i primi caratteri dell'impronta): una clip rimontata dopo il controllo torna "da fare";
  - `revisione/`: i Fogli di revisione.
  Zero clip buone è una Consegna con il solo rapporto, senza errori.
- Niente va in rete per pubblicare: un test fa la seconda passata con la rete spenta.

## Conseguenze
- Una passata completa, con ricette, montaggio e Cancello, costa quanto i comandi singoli. Le passate dopo il controllo a vista sono quasi gratis.
- I passi singoli (`shortlist`, `render`, `gate`) restano per le prove e per lavorare a mano.
- Mancano ancora le piattaforme del Profilo (Bobby solo YouTube nello Studio): per ora TESTI è scritto per TikTok, Shorts e Reels insieme.
- Il rapporto sta nella Consegna, che si perde con la sessione cloud: dopo ogni consegna rapporto, TESTI, fogli di revisione, ricette e `scelta.json` si copiano in `consegne/<AAAA-MM-GG>/` del repository privato `content-engine-dati` (ADR 0006, deciso il 29/11/2026). Niente video.
