# content-engine

Gli strumenti di creazione contenuti di Bogdan, costruiti in casa al posto di servizi come Remakeit e AICut.

- **Motore remake** (Fase 1): un link o un file diventa fino a 3 clip verticali montate, controllate e con i testi pronti.
- **Fabbrica faceless** (Fase 2): un'idea diventa uno short con voce, immagini e sottotitoli.
- **Blender 3D** (Fase 3): scene, camere e titoli 3D, render su GPU a noleggio a ore.

Il piano completo è in [`docs/PIANO.md`](docs/PIANO.md). Le regole per chi lavora sul repo sono in [`CLAUDE.md`](CLAUDE.md).

## Come si lavora

Ogni ticket è una GitHub Issue. Si lavora un ticket alla volta, su un branch `ticket/NN-nome`, con una PR verso `dev`. A fine fase si fa una sola PR da `dev` a `main`.
