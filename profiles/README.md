# Profili

Un Profilo per ogni cliente dell'agenzia o canale: `profiles/<nome>.json`, più i suoi file (logo, avatar) in `profiles/<nome>/`. La Ricetta lo indica con `"profile": "<nome>"`. Il formato e le regole sono nell'ADR 0006.

- `esempio.json` è un **cliente fittizio** (Forno Esempio): logo disegnato da noi, nessun marchio vero. Serve da modello e ai test.
- I Profili veri si mettono qui ma **non vanno nel repository** (sono materiale del cliente: `.gitignore` li tiene fuori). Dove tenerli tra una sessione e l'altra lo decide Bogdan (ADR 0006). Il logo e il canale si usano solo con il permesso del cliente.
- Controllo di un Profilo: `python3 -m content_engine profile <nome>`.

Il motore cerca `profiles/` nella cartella della Ricetta e fino a tre cartelle sopra, poi nel motore stesso.
