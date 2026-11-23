# Issue tracker: GitHub (solo API REST)

Spec e ticket di questo repo sono GitHub Issues di `LiberaMutuo/content-engine`.

**Attenzione:** dalle sessioni cloud di Claude l'API GraphQL di GitHub è bloccata, quindi `gh issue create`, `gh issue edit`, `gh pr create` e simili **non funzionano**. Si usa sempre `gh api` sugli endpoint REST del repo. In una sessione dal PC di Bogdan i comandi `gh issue ...` normali vanno bene.

`R=repos/LiberaMutuo/content-engine` negli esempi qui sotto.

## Operazioni

- **Creare un'issue**: `gh api $R/issues -f title="..." -F body=@corpo.md -f "labels[]=ready-for-agent"`. Il corpo va scritto prima in un file.
- **Leggere un'issue**: `gh api $R/issues/<n> --jq '{number,title,state,body,labels:[.labels[].name]}'` e i commenti con `gh api $R/issues/<n>/comments --jq '.[].body'`.
- **Elencare le issue aperte**: `gh api "$R/issues?state=open&per_page=100" --jq '.[] | select(.pull_request|not) | {number,title,labels:[.labels[].name]}'`.
- **Sotto-issue di una spec**: `gh api -X POST $R/issues/<spec>/sub_issues -F sub_issue_id=<id>`, dove `<id>` è l'id numerico del database (`gh api $R/issues/<n> --jq .id`), non il `#numero`.
- **Blocchi (dipendenze native)**: `gh api -X POST $R/issues/<figlio>/dependencies/blocked_by -F issue_id=<id-del-bloccante>` (id del database, come sopra). Se l'endpoint non risponde, la prima riga del corpo è `Blocked by: #<n>, #<n>`.
- **Blocchi ancora aperti**: `gh api $R/issues/<n> --jq .issue_dependencies_summary.blocked_by` (0 = si può iniziare).
- **Commentare**: `gh api $R/issues/<n>/comments -F body=@commento.md`.
- **Etichette**: `gh api $R/issues/<n>/labels -f "labels[]=..."` per aggiungere, `gh api -X DELETE $R/issues/<n>/labels/<nome>` per togliere.
- **Chiudere**: prima il commento con la spiegazione, poi `gh api -X PATCH $R/issues/<n> -f state=closed`.

## Pull request

- **Aprire una PR**: `gh api $R/pulls -f title="..." -f head=ticket/NN-slug -f base=dev -F body=@pr.md`.
- **Leggere una PR**: `gh api $R/pulls/<n>` e il diff con `gh api $R/pulls/<n> -H "Accept: application/vnd.github.diff"`.
- **Fare il merge**: `gh api -X PUT $R/pulls/<n>/merge -f merge_method=squash` (verso `dev`) oppure `merge_method=merge` (la PR finale `dev` → `main`).

## Le PR come superficie di triage

**PRs as a request surface: no.** _(Mettere `yes` se le PR esterne vanno trattate come richieste; `/triage` legge questo valore.)_

## Quando una skill dice "pubblica sull'issue tracker"

Crea una GitHub Issue con `gh api $R/issues`.

## Quando una skill dice "leggi il ticket"

Leggilo come in **Leggere un'issue** qui sopra.

## Wayfinding

Usato da `/wayfinder`. La **mappa** è una sola issue con etichetta `wayfinder:map`; i ticket sono sue sotto-issue con etichetta `wayfinder:<tipo>` (`research`/`prototype`/`grilling`/`task`). Frontiera: le sotto-issue aperte senza blocchi aperti e senza assegnatario, nell'ordine della mappa. Per risolvere un ticket: commento con la risposta, chiusura, e un rimando (sintesi + link) nella sezione "Decisions so far" della mappa.
