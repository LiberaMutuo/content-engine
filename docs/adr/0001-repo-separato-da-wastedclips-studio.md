# 0001: repo separato da wastedclips-studio

**Data:** 23/11/2026 · **Stato:** accettata

## Contesto
`wastedclips-studio` è la produzione di ogni mattina: un'attività programmata lo clona alle 09:59 e fa commit diretti su `main`. Il motore nuovo deve lavorare per ticket, con `dev` e un merge finale su `main`.

## Decisione
Il motore nasce in un repo nuovo, `content-engine`. I pezzi buoni dello Studio (sottotitoli, audio, effetti, cancello qualità) si copiano e si adattano; non si importano e non si modifica lo Studio. La routine di WastedClips passa al motore solo nella Fase 4.

## Conseguenze
Per qualche settimana lo stesso codice vive in due posti: una correzione fatta nello Studio va riportata a mano qui, finché non arriva la Fase 4.
