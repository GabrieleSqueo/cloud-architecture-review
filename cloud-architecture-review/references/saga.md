# Saga pattern

Una saga sostituisce una transazione distribuita (2PC) con una sequenza di **transazioni locali**, ognuna con una **compensazione** che ne annulla semanticamente l'effetto se un passo successivo fallisce. Garantisce consistenza *eventuale*, non isolamento.

## Checklist

### Progettazione
- [ ] La saga è davvero necessaria: l'operazione tocca dati posseduti da **servizi diversi**. Se tutti i dati sono nello stesso DB, una transazione locale è più semplice e corretta.
- [ ] Lo stile è scelto consapevolmente:
  - **Orchestrazione** (un orchestratore invia comandi e tiene lo stato): preferibile con molti passi, logica condizionale, necessità di visibilità sullo stato.
  - **Coreografia** (ogni servizio reagisce a eventi): adatta a flussi brevi (2-4 passi); oltre, il flusso diventa difficile da seguire e da modificare.
- [ ] Ogni passo ha una **compensazione** definita, oppure è dichiarato esplicitamente come:
  - **pivot transaction** (punto di non ritorno: dopo, la saga può solo andare avanti),
  - **retriable transaction** (dopo il pivot: deve riuscire, con retry finché necessario).
- [ ] L'ordine dei passi mette prima quelli **compensabili** e più probabili a fallire, poi il pivot, poi i retriable (es. riserva magazzino → autorizza pagamento → [pivot] conferma ordine → invia email).
- [ ] Le compensazioni sono **semantiche**, non rollback tecnici: "annulla prenotazione", "emetti rimborso", non "DELETE riga".

### Correttezza
- [ ] **Stato della saga persistito** (orchestratore: tabella/saga log; coreografia: stato nelle entità, es. `ordine.status = PENDING_PAYMENT`). Uno stato solo in memoria si perde al riavvio.
- [ ] Ogni passo e ogni compensazione è **idempotente** (i messaggi possono arrivare più volte).
- [ ] Le compensazioni gestiscono il caso in cui il passo da compensare **non sia mai avvenuto** o sia ancora in corso (es. compensazione che arriva prima del comando originale).
- [ ] Esiste una strategia per **compensazioni che falliscono**: retry, poi escalation (DLQ, alert, intervento manuale). Una compensazione che fallisce in silenzio lascia il sistema incoerente in modo permanente.
- [ ] **Timeout della saga**: se un passo non risponde entro un tempo massimo, la saga compensa o va in stato di errore visibile. Senza timeout, le saghe restano "appese" per sempre.
- [ ] Comandi/eventi della saga sono pubblicati in modo **atomico** con la transazione locale (outbox pattern, vedi `events.md`).
- [ ] Ogni messaggio porta un **saga id / correlation id**.

### Isolamento (anomalie)
Le saghe non hanno la "I" di ACID. Verifica che il design gestisca:
- [ ] **Lost update**: una saga sovrascrive modifiche di un'altra.
- [ ] **Dirty read**: un'altra operazione legge dati di una saga non ancora completata (es. credito "riservato" ma poi compensato).
Contromisure: **semantic lock** (stati `*_PENDING` che bloccano altre operazioni), commutative updates, versioning/optimistic locking, rilettura del valore prima del passo critico.

### Osservabilità
- [ ] È possibile sapere **in che stato è ogni saga** e quali sono bloccate/fallite.
- [ ] Metriche su saghe completate, compensate, in timeout.

## Segnali nel codice
- Chiamate HTTP in sequenza dentro un unico handler con `try/catch` che "annulla" i passi precedenti → saga in memoria, non sopravvive a un crash.
- `@Transactional` che avvolge chiamate a servizi remoti → falsa sensazione di atomicità.
- Handler di eventi di compensazione assenti o con `// TODO`.
- Framework: Axon (Java), Eventuate Tram, MassTransit (sagas/state machine, .NET), NServiceBus, Temporal, Camunda/Zeebe, AWS Step Functions, Azure Durable Functions, Spring State Machine. La presenza di un framework non garantisce la correttezza: verifica comunque compensazioni e idempotenza.

## Scenari di fallimento da simulare
1. Passo 3 di 4 fallisce → i passi 1 e 2 vengono compensati? In che ordine (inverso)?
2. L'orchestratore va in crash dopo aver inviato il comando del passo 2 ma prima di salvare lo stato → al riavvio, reinvia il comando? Il partecipante lo deduplica?
3. La risposta del passo 2 arriva dopo il timeout, quando la compensazione è già partita.
4. La compensazione del pagamento fallisce perché il gateway è giù.
