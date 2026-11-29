# Piano di content-engine

Deciso con Bogdan il 23/11/2026, al termine della fase di pianificazione.

## Processo

1. **Pianificazione**: interrogatorio sulle decisioni (`grill-me`), fino a quando non resta niente di sottinteso.
2. **Fasi di costruzione**: la tabella qui sotto.
3. **Ticket**: ogni fase diventa una spec (`to-spec`) e una serie di ticket con dipendenze (`to-tickets`), su GitHub Issues.
4. **Un ticket alla volta**: branch `ticket/NN-nome` partendo da `dev`, poi `implement` + `tdd`, PR verso `dev` (`pr`), `code-review`, merge in `dev`.
5. **Merge finale**: a fine fase, una sola PR da `dev` a `main`.

## Fasi

Riordinate con Bogdan il 29/11/2026, a Fase 1 chiusa (i faceless passano prima della ricerca: ogni mese di ritardo è un mese di ore di visualizzazione perse per il programma partner di YouTube): le campagne di clipping sono in pausa e la priorità è il suo account IG (pubblico italiano). Regola: gli strumenti a pagamento si rifanno in casa, su modelli open con licenza commerciale; si paga solo la potenza di calcolo, quando serve.

| Fase | Cosa | Stato | Costo previsto |
|---|---|---|---|
| 0. Fondamenta | Repo, regole, skill di Matt, `dev`, test, installazione automatica a ogni sessione | fatta | 0 € |
| 1. Motore remake | Link o file → fino a 3 clip montate, controllate e con i testi | fatta (29/11/2026) | 0 € |
| 2. Linea IG di Bogdan | Brand e Profilo; motore copy (script, caption, primo commento) con il suo Cancello anti-slop; montaggio del girato (pause ed errori tagliati, voce pulita, sottotitoli, zoom, grafiche Remotion, copertina) | prossima | 0 € |
| 3. Faceless | Due canali ("La Mossa" in italiano, storie vere dimenticate in inglese): script → voce → immagini → montaggio, uno Short al giorno e un video lungo a settimana per canale (si parte da `storie/make_story.py` di wastedclips-studio) | | 0 €; GPU a noleggio solo se un test lo giustifica |
| 4. Ricerca e dati | Competitor e contenuti da fonti ufficiali (API Meta e YouTube, vidIQ, pagine pubbliche); numeri dei video di Bogdan e dei faceless che tornano al motore copy | | 0 € |
| 5. Avatar e video AI | Avatar che parla e video generati, con modelli open su GPU a noleggio, solo dopo un test di qualità | | pochi €/mese |
| 6. Blender 3D | Scene, camere, titoli 3D, poi personaggi; render su GPU a noleggio a ore | | pochi €/mese |
| 7. WastedClips sul motore | La routine "clip del giorno" passa a content-engine, quando riaprono le campagne | | 0 € |
| 8. Servizio in abbonamento | Accesso alla suite per clienti e accademia: server, account, pagamenti e un cervello via API al posto di Claude in sessione | | server fisso + API |

Tetto di spesa: 50 €/mese, e ogni spesa solo con l'ok esplicito di Bogdan.

Limiti che non cambiano con il riordino:
- **Mai pubblicare**: il motore prepara, Bogdan pubblica (anche nella Fase 4, niente "pubblica ovunque").
- **Ricerca solo da fonti ufficiali o pubbliche**: niente login con account, niente proxy per aggirare i blocchi, niente liste di follower o commentatori (dati personali).
- **Solo contenuti con i diritti**: i video degli altri si studiano nei numeri, non si ripubblicano.

## Decisioni della Fase 1

Numeri delle fasi aggiornati al riordino del 29/11/2026.

- Fonti: file caricato, link YouTube, VOD Twitch. Kick quando una campagna lo chiede. L'idea in testo arriva con il motore copy (Fase 2) e i faceless (Fase 3).
- Solo contenuti con i diritti: campagne di clipping, clienti dell'agenzia, materiale di Bogdan.
- Lo usa Bogdan tramite Claude, da riga di comando. Niente server.
- Il "cervello" che sceglie i momenti e scrive hook, note e domande è Claude nella sessione: nessuna API a pagamento.
- Automatico con cancello di qualità: il motore propone e monta, il cancello scarta le clip deboli, Bogdan guarda e pubblica.
- Sottotitoli nella lingua del video; traduzione IT/EN opzionale; niente doppiaggio.
- Nessuna GPU fino alla Fase 5: tutto gira su CPU nelle sessioni cloud, salvo un test che giustifichi il noleggio.
- `wastedclips-studio` resta intatto fino alla Fase 7.

## Decisioni della Fase 2 (pianificazione in corso)

- Account: l'IG di Bogdan da circa 13k follower, nato nel 2018 sul fitness e poi personale. Pubblico italiano.
- Di cosa parla: business online, con al centro la nascita della sua agenzia di clipping; perché non serve più montare a mano; accademia di clipping, 1 to 1, account faceless e come monetizzarli.
- Il brand del progetto non c'è ancora: nome, colori, font, logo e tono sono il primo pezzo della fase.
- Motore copy: scrive Claude in sessione con le skill di copy, partendo dalla voce vera di Bogdan (trascrizioni dei suoi video), dalle parole del pubblico e da una libreria di script italiani smontati nella struttura. Tre versioni per pezzo. Un Cancello del copy boccia le frasi da AI, l'hook fuori dalla prima riga, il niente di concreto, più di un'idea per pezzo e la durata sbagliata letta a voce.
- Niente promesse di guadagno o numeri che non si possono dimostrare: nel copy, nei video e nelle descrizioni.
- Il piano di crescita della prova gratuita di Meta One Max entra come materiale di partenza, insieme alle statistiche esportate.
- Brand personale: **Bogdan Iancu**. Agenzia: **Buzzcut** ("We cut. You buzz."; domini liberi al 29/11: buzzcutagency.com e buzzcutclips.com; nome utente @buzzcut.agency). Colori comuni: antracite `#121212`, bianco `#FFFFFF`, verde lime `#C6FF00` (nei Profili il lime è evidenza e riquadro; l'accento sul riquadro bianco dell'hook è il verde scuro `#5A8C00`, perché il lime su bianco non si legge). Font: Archivo Black per tutto, perché il Profilo del motore ha un solo font (hook e sottotitoli devono essere lo stesso); Inter per il testo lungo arriverà se un ticket aggiunge un secondo font. Provato su parlato italiano il 29/11: i sottotitoli stanno su una riga. Profili e loghi in `content-engine-dati`.
- Girato: un po' di tutto (parlato seduto, in movimento, schermo + voce, dietro le quinte), secondo il piano dei contenuti. Audio da microfono USB al PC, poi un DJI a clip.
- Bogdan studia lo script, improvvisa qualche passaggio e a volte registra a pezzi: il montaggio del girato toglie da solo pause e frasi ripetute e tiene l'ultima versione buona di ogni frase.

## Decisioni della Fase 3 (faceless)

- Due canali ora, il terzo a febbraio 2027 scelto con i numeri dei primi due.
- **"La Mossa"** (nome provvisorio), in italiano: storie vere di aziende e imprenditori, ognuna costruita sulla mossa che ha cambiato tutto. Voce di Bogdan, senza faccia. Stesso pubblico dell'accademia: porta gente a lui.
- **Storie vere dimenticate**, in inglese per un pubblico USA e UK: storia, guerre, imprese, misteri. Voce AI open. Stile illustrato e animato; il 3D semi-realistico arriva con le Fasi 5 e 6.
- Per canale: uno Short da 45–70 s al giorno e un video lungo da 8–12 min a settimana. I soldi di YouTube stanno nei video lunghi; gli Shorts servono a crescere.
- Contro la regola dei contenuti "prodotti in serie" di YouTube: ogni video ha ricerca vera, fonti e un punto di vista; niente stampini uguali tra un video e l'altro.
- Immagini solo con i diritti: pubblico dominio, licenze libere con attribuzione, foto stock con licenza (Unsplash), grafiche nostre (Remotion). Niente foto prese dal web senza licenza.
- TikTok e IG dei faceless si pubblicano a mano dal Samsung S8+ e servono a portare gente su YouTube.
- Dal 1° febbraio 2027 il programma partner di YouTube chiede 8.000 ore di visualizzazione in un anno o 20 milioni di visualizzazioni Shorts in 90 giorni: i video lunghi partono dalla prima settimana.

