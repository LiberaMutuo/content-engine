# Piano di content-engine

Deciso con Bogdan il 23/11/2026, al termine della fase di pianificazione.

## Processo

1. **Pianificazione**: interrogatorio sulle decisioni (`grill-me`), fino a quando non resta niente di sottinteso.
2. **Fasi di costruzione**: la tabella qui sotto.
3. **Ticket**: ogni fase diventa una spec (`to-spec`) e una serie di ticket con dipendenze (`to-tickets`), su GitHub Issues.
4. **Un ticket alla volta**: branch `ticket/NN-nome` partendo da `dev`, poi `implement` + `tdd`, PR verso `dev` (`pr`), `code-review`, merge in `dev`.
5. **Merge finale**: a fine fase, una sola PR da `dev` a `main`.

## Fasi

| Fase | Cosa | Costo previsto |
|---|---|---|
| 0. Fondamenta | Repo, regole, skill di Matt, `dev`, test, installazione automatica a ogni sessione | 0 € |
| 1. Motore remake | Link o file → fino a 3 clip montate, controllate e con i testi | 0 € |
| 2. Fabbrica faceless | Idea → script → voce → immagini → montaggio (si parte da `storie/make_story.py` di wastedclips-studio) | 0 €; voce a pagamento solo se un test lo giustifica |
| 3. Blender 3D | Scene, camere, titoli 3D, poi personaggi; render su GPU a noleggio a ore | pochi €/mese |
| 4. WastedClips sul motore | La routine "clip del giorno" passa a content-engine | 0 € |
| 5. Web app (forse) | Solo se clipper del corso o clienti la chiedono davvero | server fisso |

Tetto di spesa: 50 €/mese, e ogni spesa solo con l'ok esplicito di Bogdan.

## Decisioni della Fase 1

- Fonti: file caricato, link YouTube, VOD Twitch. Kick quando una campagna lo chiede. L'idea in testo è la Fase 2.
- Solo contenuti con i diritti: campagne di clipping, clienti dell'agenzia, materiale di Bogdan.
- Lo usa Bogdan tramite Claude, da riga di comando. Niente server.
- Il "cervello" che sceglie i momenti e scrive hook, note e domande è Claude nella sessione: nessuna API a pagamento.
- Automatico con cancello di qualità: il motore propone e monta, il cancello scarta le clip deboli, Bogdan guarda e pubblica.
- Sottotitoli nella lingua del video; traduzione IT/EN opzionale; niente doppiaggio.
- Nessuna GPU fino alla Fase 3: tutto gira su CPU nelle sessioni cloud.
- `wastedclips-studio` resta intatto fino alla Fase 4.
