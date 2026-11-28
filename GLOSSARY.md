# Glossario

Le parole del progetto. Nei ticket, nei test e nel codice si usano questi termini (nel codice, il nome inglese tra parentesi).

- **Fonte** (`source`): da dove arriva il materiale: file caricato, link YouTube, VOD Twitch. Ogni fonte ha un adattatore che consegna un **Sorgente**.
- **Copia leggera** (`light copy`): per una Fonte link, il video intero a bassa risoluzione con l'audio pieno: serve a trascrivere, trovare i momenti e fare le anteprime. L'HD si scarica solo per i Segmenti delle Clip.
- **Sorgente** (`Source` in `content_engine.sources`): quello che il motore usa di una Fonte: la timeline intera in un file locale (il file stesso, o la Copia leggera) e, per ogni tratto, il file nella qualità migliore (il file stesso, o una sezione HD).
- **Trascrizione** (`transcript`): le parole del Sorgente con i tempi di inizio e fine di ognuna, nella lingua del video (rilevata, oppure indicata nella Ricetta quando il rilevamento sbaglia).
- **Segmento** (`segment`): un tratto `[inizio, fine]` del Sorgente, in secondi, che entra nella Clip; la Clip è la sequenza dei Segmenti. Un terzo valore `[inizio, fine, velocità]` (da 1,0 a 1,6) lo accelera: serve ai tratti di passaggio senza parlato.
- **Base dei diritti** (`rights`): perché possiamo usare il Sorgente: `campagna`, `cliente` o `proprio`. Senza, il motore non lavora.
- **Momento** (`moment`): un tratto del Sorgente che può diventare una clip, con inizio, fine e il motivo per cui funziona.
- **Candidato** (`candidate`): una finestra di 15–60 s del Sorgente (meno solo se il Sorgente è più corto) proposta dalla Shortlist, con la preparazione prima del picco, il testo, le parole con i tempi, i segnali, il motivo e i tratti morti. Diventa un Momento solo se Claude la sceglie.
- **Shortlist**: l'elenco dei Candidati, dal più forte, con un'anteprima a fotogrammi per ognuno (`work/<id>/SHORTLIST.md`, `cand_NN.png`), da cui si scelgono i Momenti.
- **Tratto a quadretti** (`blocky`): nelle live Twitch, i pezzi in cui il bitrate dell'HD scende sotto 1,6 Mbps perché la connessione dello streamer è calata: l'immagine è a blocchi e nessun filtro la salva. La Shortlist li segna, il render li ricontrolla secondo per secondo e rifiuta i Segmenti che li toccano o che non riesce a misurare (ADR 0004).
- **Tratto morto** (`dead`): dentro un Candidato, oltre 1,5 s di **silenzio** (`mute`: si taglia) o di suono **senza parole** (`no_speech`: nel parlato si taglia, nel gameplay spesso è azione e si accelera).
- **Ricetta** (`recipe`): il file JSON che descrive una clip: tagli, layout, hook, note, domanda finale, effetti, profilo.
- **Clip**: il video verticale 1080×1920 montato da una Ricetta.
- **Layout** (`layout`): come il video orizzontale diventa verticale. Per il parlato è il Reframe (sotto). Per il gioco con la webcam: `split` (gioco sopra, webcam sotto), `facefirst` (webcam sopra, gioco sotto), `letter` (pannello gioco su fondo scuro, webcam facoltativa in un riquadro), `full` (gioco a tutto schermo con la webcam in un riquadro). Il riquadro della webcam è `face`.
- **Reframe**: i layout del parlato: `center` (ritaglio fisso al centro), `auto` (il ritaglio segue il volto; con due persone taglia su chi parla, o le inquadra insieme se sono vicine), `stack` (due persone una sopra l'altra). Due persone vuol dire due volti visti insieme, spesso: una persona che attraversa l'inquadratura resta una. Il ritaglio salta (stacco netto) all'inizio di ogni Segmento e quando cambia l'inquadratura; altrimenti scorre piano.
- **Hook**: la scritta che apre la Clip e resta fino alla Domanda finale (o fino alla fine); massimo 8 parole, una parola d'accento tra `*asterischi*`, sempre vera rispetto alla Clip. Tre stili: `box` (riquadro bianco), `card` (scheda con avatar e nome del canale), `kinetic` (parole che entrano una alla volta e poi si spostano in un angolo).
- **Note** (`notes`): 1–2 righe di racconto nostro sopra la clip: contesto o giudizio, mai una ripetizione dei sottotitoli.
- **Domanda finale** (`ask`): la domanda a schermo alla fine della clip, specifica sul contenuto.
- **Cartello** (`cards`): uno schermo nero con la scritta di un salto temporale ("2 MINUTES LATER..."); sotto, l'audio della live si abbassa.
- **Beat** (`beats`): i secondi del Sorgente dove succede qualcosa: `punch` (le reazioni, dove il quadro si stringe con il punch-in) e `payoff` (il momento forte, con l'effetto sonoro e, se chiesti, scossa e lampo).
- **Effetti sonori nostri** (`sfx`): suoni sintetizzati dal motore (whoosh, boom, pop, ding, riser), mai presi da altri. Si abbassano quando c'è voce; il whoosh resta più basso degli altri.
- **Cancello** (`gate`): l'insieme di controlli automatici e a vista che una Clip deve superare per essere consegnata. Meglio zero clip che una clip debole.
- **Pannello gioco** (`panel`): nei layout di gioco, la parte della Clip dove sta l'immagine del gioco (sopra la webcam in `split`, sotto in `facefirst`, la fascia in `letter`, tutto il quadro in `full`). Il render scrive dov'è in `work/<id>/clip.json`, con i payoff, i lampi e le righe coperte dai testi; il Cancello guarda solo lì, senza i testi.
- **Foglio di revisione** (`review_sheet`): l'immagine con l'esito del Cancello e i suoi motivi, 10 fotogrammi della Clip (il primo, l'ultimo e quelli subito dopo i payoff, segnati PAYOFF) e i tratti bocciati in rosso: serve al controllo a vista.
- **Profilo** (`profile`): le impostazioni di un cliente o di un canale, in `profiles/<nome>.json`: colori d'accento e di evidenza, font, logo, canale, CTA, lingua, hashtag, campagna a pagamento (la scritta AD) e durate per il Cancello. La Ricetta lo indica e vince sui suoi campi, tranne la scritta AD (ADR 0006). Il suo **Stile** (`Brand`) sono i colori (accento, evidenza, riquadro) e il font con cui il render disegna hook, sottotitoli, CTA e cartelli.
- **Consegna** (`delivery`): le Clip che superano il Cancello più il file TESTI con descrizione, primo commento e checklist, mandati a Bogdan.
