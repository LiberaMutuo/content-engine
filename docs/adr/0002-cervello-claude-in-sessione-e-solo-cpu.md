# 0002: il cervello è Claude nella sessione, e fino alla Fase 3 solo CPU

**Data:** 23/11/2026 · **Stato:** accettata

## Contesto
Budget fino a 50 €/mese, oggi 31 € disponibili. Il PC di Bogdan non ha una GPU adatta. Remakeit e AICut usano modelli AI a pagamento per scegliere i momenti e scrivere i testi.

## Decisione
- La scelta dei Momenti e la scrittura di hook, note e domande la fa Claude nella sessione, leggendo la Trascrizione e i fogli di anteprima. Il codice prepara i dati e monta; non chiama API di modelli linguistici.
- Tutto gira su CPU nelle sessioni cloud: trascrizione con faster-whisper, montaggio con ffmpeg.
- La GPU si noleggia a ore (non a mese) solo dalla Fase 3, per Blender e la generazione AI, con l'ok di Bogdan sulla spesa.

## Conseguenze
- Nessun costo fisso nella Fase 1.
- Il motore non è automatico senza una sessione di Claude: una web app (Fase 5) richiederebbe un modello via API e quindi un costo.
- Le sessioni cloud non conservano nulla installato: `setup.sh` deve rimettere tutto a posto in pochi minuti.
