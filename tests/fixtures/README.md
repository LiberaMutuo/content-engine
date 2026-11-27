# Fixture dei test

Unici file audio ammessi nel repository: piccoli, sintetici, fatti da noi. Nessun diritto di terzi.

- `speech_it.opus`, `speech_en.opus`: due frasi lette dalla voce sintetica di espeak-ng (~7 s, ~20 KB ciascuna). Servono a provare la trascrizione in italiano e in inglese. Si rigenerano con `tests/fixtures/make_speech.sh` (serve `apt install espeak-ng`).

La voce di espeak-ng è robotica: il modello Whisper `small` scambia l'italiano per latino, `base` lo riconosce. Per questo i test usano `base`.
