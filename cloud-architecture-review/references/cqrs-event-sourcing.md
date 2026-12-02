# CQRS ed Event Sourcing

Sono due pattern distinti che spesso compaiono insieme:
- **CQRS**: modello di scrittura (comandi, regole, invarianti) separato dal modello di lettura (query, viste ottimizzate). Non richiede event sourcing né database separati.
- **Event Sourcing (ES)**: lo stato di un aggregato non è salvato come riga aggiornata, ma come **sequenza di eventi**; lo stato corrente si ottiene riapplicandoli.

## Prima domanda: servono davvero?
- [ ] CQRS è giustificato da esigenze reali: carichi di lettura e scrittura molto diversi, viste che aggregano dati di più fonti, query che il modello di scrittura renderebbe lente o complicate.
- [ ] ES è giustificato da esigenze reali: audit completo, ricostruzione di stati passati, logica temporale, molti consumer interessati alla storia. Applicato a semplici CRUD aggiunge complessità senza beneficio → segnalalo (🟡/🟠).
- [ ] CQRS/ES sono applicati **ai bounded context che ne hanno bisogno**, non a tutto il sistema per uniformità.

## Checklist CQRS
- [ ] I comandi non restituiscono dati di lettura complessi (al massimo id, versione, esito); le query non modificano stato.
- [ ] Il lato scrittura valida le **invarianti** usando il proprio modello, **non** il read model (che può essere in ritardo).
- [ ] La **consistenza eventuale** del read model è gestita lato UX/API: read-your-own-writes dove serve (restituire la versione e attendere, leggere dal write model per l'utente che ha appena scritto, UI ottimistica).
- [ ] Le proiezioni sono aggiornate in modo **idempotente** e tracciano la posizione (checkpoint/offset) nella stessa transazione dell'aggiornamento della vista.
- [ ] Le proiezioni sono **ricostruibili** da zero (replay) e c'è una procedura per farlo (es. nuova versione della vista costruita in parallelo, poi switch).
- [ ] Il lag delle proiezioni è monitorato.

## Checklist Event Sourcing
- [ ] **Event store** con append atomico e **controllo di concorrenza ottimistico** (expected version): due comandi concorrenti sullo stesso aggregato non possono entrambi scrivere l'evento N+1.
- [ ] Gli eventi sono **immutabili**: mai modificati o cancellati nello store. Le correzioni avvengono con eventi compensativi.
- [ ] Gli eventi descrivono **fatti di business** (`ItemAddedToCart`), non cambi di campo (`CartUpdated` con il diff), né comandi.
- [ ] **Versionamento degli eventi**: upcasting o eventi versionati (`OrderPlacedV2`) per leggere la storia vecchia con codice nuovo. Senza, il primo cambio di schema rompe la ricostruzione.
- [ ] **Snapshot** per aggregati con storie lunghe, trattati come ottimizzazione (ricostruibili dagli eventi e invalidabili).
- [ ] La funzione `apply(event)` è **deterministica e senza effetti collaterali**: niente chiamate esterne, niente `now()`, niente random durante il replay. Effetti collaterali solo nella gestione del comando o in processi a valle.
- [ ] **Eventi interni vs eventi pubblici**: gli eventi dello store sono un dettaglio interno del servizio; verso gli altri servizi si pubblicano eventi di integrazione stabili (altrimenti ogni refactoring interno rompe i consumer).
- [ ] Pubblicazione degli eventi verso il broker affidabile (subscription sullo store, CDC o outbox): l'evento salvato deve arrivare ai consumer anche in caso di crash.
- [ ] **Dati personali / GDPR**: strategia per il diritto all'oblio in uno store immutabile (crypto-shredding, dati personali fuori dagli eventi).

## Segnali nel codice
- Framework: Axon, EventStoreDB/KurrentDB, Marten (.NET), Eventuous, EventSourcing (Python), Akka Persistence, Lagom.
- Tabella `events` con colonne `aggregate_id`, `version`, `type`, `payload` e vincolo unico su (`aggregate_id`, `version`) → bene. Senza vincolo unico → concorrenza non protetta (🔴).
- Metodi `apply`/`when`/`on` che chiamano repository, client HTTP o `DateTime.Now` → replay non deterministico (🔴).
- Read model interrogato dentro un command handler per validare regole (🟠).
- Eventi dello store pubblicati tali e quali su Kafka verso altri team (🟠).

## Scenari di fallimento da simulare
1. Due richieste concorrenti aggiungono articoli allo stesso carrello → entrambe vincono?
2. Si aggiunge un campo obbligatorio a un evento → gli eventi di 2 anni fa si caricano ancora?
3. La proiezione va in crash a metà di un batch → al riavvio applica due volte gli stessi eventi?
4. L'utente crea un ordine e ricarica subito la lista → l'ordine non c'è: è accettabile o va gestito?
