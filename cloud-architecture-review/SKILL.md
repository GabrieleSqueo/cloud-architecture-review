---
name: cloud-architecture-review
description: Revisiona e verifica la progettazione e il corretto funzionamento di sistemi cloud-native a microservizi - decomposizione in servizi e bounded context, Saga pattern (orchestrazione/coreografia, compensazioni), architettura esagonale Ports and Adapters, architettura event-driven (outbox, idempotenza, versioning degli eventi, DLQ), CQRS ed Event Sourcing, DDD tattico (aggregati, invarianti) - e genera test architetturali (ArchUnit, NetArchTest, import-linter, dependency-cruiser) da mettere in CI. Usa questa skill ogni volta che l'utente chiede di revisionare, validare, verificare o migliorare un'architettura a microservizi, un repository con più servizi, un diagramma o documento di design cloud, un flusso di transazioni distribuite, un sistema con Kafka/RabbitMQ/SQS/EventBridge/Service Bus, un event store o delle proiezioni CQRS, il disegno degli aggregati, o chiede "è progettato bene?", "dove si rompe?", "manca qualcosa?", anche se non nomina esplicitamente saga, esagonale o eventi.
---

# Cloud Architecture Review

Questa skill guida una revisione architetturale di sistemi distribuiti cloud-native. L'obiettivo non è elencare buone pratiche astratte, ma trovare **i punti concreti in cui il sistema produrrà dati incoerenti, perderà messaggi, si accoppierà in modo fragile o non scalerà**, spiegando perché e come correggerli.

Rispondi nella lingua dell'utente.

## 1. Capire cosa si sta revisionando

L'input può essere di tre tipi, spesso combinati:

- **Codice** (repo, cartella, file allegati) → la revisione verifica come il sistema è *effettivamente* costruito.
- **Documentazione di design** (ADR, README, diagrammi C4, sequence diagram, testo libero) → la revisione verifica la progettazione *dichiarata*.
- **Descrizione verbale** dell'utente → fai le domande indispensabili (massimo 2-3) solo se senza risposta la revisione sarebbe un tiro a indovinare; altrimenti dichiara le assunzioni e procedi.

Se hai sia codice che design, il valore più alto sta nelle **discrepanze** tra i due: un design che dichiara "outbox pattern" mentre il codice fa `save()` e poi `publish()` in due passi è un finding critico.

Se c'è un repository, esegui prima lo scanner per avere una mappa rapida:

```bash
python scripts/scan_repo.py <percorso-repo>            # report leggibile
python scripts/scan_repo.py <percorso-repo> --json     # output strutturato
```

Lo scanner è euristico: individua servizi, broker e librerie di messaging, indizi di outbox/saga/idempotenza, possibili database condivisi e import di framework dentro le cartelle di dominio. Usa i suoi risultati come **punti da verificare leggendo il codice**, mai come finding già confermati.

## 2. Le aree di verifica

Per ogni area c'è un file di riferimento con la checklist completa, i segnali da cercare nel codice e gli anti-pattern tipici. Leggi solo quelli pertinenti al sistema in esame (se il sistema non usa saga, non serve `saga.md`, ma segnala se *dovrebbe* usarle).

| Area | Quando leggerla | File |
|---|---|---|
| Microservizi e decomposizione | Sempre, se ci sono più servizi | `references/microservices.md` |
| Saga pattern | Operazioni che toccano dati di più servizi | `references/saga.md` |
| Ports and Adapters (esagonale) | Revisione della struttura interna di uno o più servizi | `references/hexagonal.md` |
| Architettura a eventi | Presenza di broker, eventi, pub/sub, CDC | `references/events.md` |
| CQRS ed Event Sourcing | Read model separati, proiezioni, event store | `references/cqrs-event-sourcing.md` |
| DDD tattico | Logica di business significativa; dubbi su dove servano transazioni o saga | `references/ddd-tactical.md` |

Le aree sono collegate e i problemi più gravi stanno spesso nei punti di contatto. Esempi da tenere a mente:
- Una saga coreografata è affidabile solo quanto la pubblicazione degli eventi su cui si regge → se manca l'outbox, la saga può bloccarsi a metà senza che nessuno se ne accorga.
- Un adapter di messaging che conosce il modello di dominio di un altro servizio rompe sia l'esagonale sia l'autonomia dei microservizi.
- Un database condiviso rende inutile la saga (si potrebbe usare una transazione locale) e insieme annulla l'indipendenza di deploy.
- Aggregati disegnati male generano saghe inutili (aggregati spezzati senza motivo) o contesa e lock (aggregati troppo grandi): prima di giudicare una saga, chiediti se i confini degli aggregati sono giusti.
- In un sistema event-sourced lo store è la fonte di verità e gli eventi pubblici devono esserne una traduzione stabile, non una copia.

## 3. Come verificare il "corretto funzionamento"

Non fermarti alla struttura statica. Per ogni flusso di business importante (es. "crea ordine", "pagamento", "rimborso") percorri mentalmente lo scenario e chiediti cosa succede quando:

1. **Il processo muore** tra la scrittura sul DB e la pubblicazione dell'evento.
2. **Il messaggio arriva due volte** (at-least-once è la norma su tutti i broker cloud).
3. **I messaggi arrivano in ordine diverso** da quello di invio.
4. **Un servizio a valle è giù** o risponde lentamente (timeout, retry, circuit breaker).
5. **Un passo della saga fallisce** dopo che i passi precedenti hanno avuto successo, e **la compensazione stessa fallisce**.
6. **Lo schema di un evento cambia** mentre i consumer vecchi sono ancora in produzione.
7. **Due richieste concorrenti** modificano la stessa risorsa.

Questi scenari sono il modo più efficace per trasformare una checklist in finding concreti. Quando trovi un problema, descrivi lo scenario di fallimento specifico ("se il pod di `order-service` viene terminato dopo la riga 42, l'ordine resta PENDING per sempre e il pagamento non parte mai"), perché è ciò che convince un team a correggerlo.

Se l'utente lo chiede, o se il sistema ha test, proponi test concreti per questi scenari (test di idempotenza, test di compensazione, contract test, chaos test).

## 4. Rendere la revisione permanente: test architetturali

Quando la revisione riguarda codice, non fermarti al report: per i finding strutturali (dipendenze esagonali, cicli, confini tra servizi/moduli, entità ORM nel dominio) proponi i **test architetturali** che impediscono di reintrodurli, scritti sui package/cartelle reali del progetto e pronti da aggiungere in CI. Per i finding di comportamento (idempotenza, compensazioni, outbox) proponi test di integrazione mirati. Template e regole in `references/architecture-tests.md`.

Se l'utente chiede solo il report, metti i test in una sezione finale breve oppure offrili in una riga; se chiede esplicitamente i test, generali completi.

## 5. Classificazione dei finding

Assegna a ogni finding una severità, in base all'impatto reale e non alla distanza dalla teoria:

- **🔴 Critico**: perdita o corruzione di dati, incoerenza permanente, doppio addebito, saga che può bloccarsi senza recupero, falla di sicurezza.
- **🟠 Alto**: accoppiamento che impedisce deploy indipendenti, assenza di gestione dei guasti su un percorso principale, impossibilità di evolvere gli eventi.
- **🟡 Medio**: violazioni strutturali che aumentano costo e rischio nel tempo (dominio che dipende dal framework, adapter con logica di business, mancanza di osservabilità/correlation id).
- **🔵 Basso / suggerimento**: miglioramenti di chiarezza, naming, convenzioni.

Sii onesto anche nel senso opposto: se una parte è progettata bene, dillo brevemente. E non segnalare come problema una scelta deliberata e ragionevole per il contesto (es. un monolite modulare per un team di 3 persone non è un errore perché "non è a microservizi").

## 6. Formato del report

Usa il template in `references/report-template.md`. In sintesi:

1. **Sintesi** (3-5 righe): giudizio complessivo e i 3 problemi più importanti.
2. **Mappa del sistema**: servizi, responsabilità, comunicazioni (sincrone/asincrone), broker, database. Se aiuta, un diagramma Mermaid.
3. **Finding** ordinati per severità, ognuno con: area, dove (file:riga o elemento del design), problema, scenario di fallimento, correzione proposta (con snippet se utile).
4. **Punti di forza**.
5. **Piano d'azione** prioritizzato.
6. **Test architetturali proposti** (quando la revisione riguarda codice).

Per revisioni piccole (un singolo file, una domanda puntuale) non serve il report completo: rispondi direttamente con i finding pertinenti.
