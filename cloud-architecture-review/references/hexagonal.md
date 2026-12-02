# Ports and Adapters (architettura esagonale)

Il nucleo applicativo (dominio + casi d'uso) è al centro e **non dipende da nulla di tecnico**. Comunica con l'esterno tramite **porte** (interfacce definite dal nucleo). Gli **adapter** implementano o usano le porte per collegare tecnologie specifiche.

- **Porte in ingresso (driving/primary)**: interfacce dei casi d'uso (`PlaceOrderUseCase`), invocate da adapter in ingresso (controller REST, consumer di messaggi, CLI, scheduler).
- **Porte in uscita (driven/secondary)**: interfacce di cui il nucleo ha bisogno (`OrderRepository`, `PaymentGateway`, `EventPublisher`), implementate da adapter in uscita (JPA, client HTTP, producer Kafka).

## Regola fondamentale: direzione delle dipendenze
Tutte le dipendenze del codice puntano **verso il centro**. Il dominio non importa nulla da adapter o framework; gli adapter importano il dominio.

## Checklist

### Nucleo (domain + application)
- [ ] Nessun import di framework web, ORM, client di broker, SDK cloud nel dominio (es. `org.springframework.*` tranne eventualmente annotazioni DI concordate, `javax.persistence`/`jakarta.persistence`, `@Entity`, `kafka`, `boto3`, `@aws-sdk`, `express`, `fastapi`, `sqlalchemy`, `typeorm`, `mongoose`).
- [ ] Le entità di dominio **non sono le entità ORM**: se coincidono, il modello di dominio è vincolato dallo schema del DB. Accettabile in servizi semplici se è una scelta consapevole, ma va segnalato.
- [ ] La logica di business sta nel dominio/casi d'uso, **non** nei controller, negli handler di messaggi o nei repository.
- [ ] Il dominio è testabile con test unitari puri, senza container, DB o broker.
- [ ] Le porte sono definite **nel linguaggio del dominio** (`findPendingOrders()`, non `executeQuery(sql)`), dal lato del nucleo.

### Adapter
- [ ] Gli adapter sono **sottili**: traducono (DTO ↔ dominio, eccezioni tecniche ↔ errori di dominio) e delegano.
- [ ] Un adapter in ingresso **non chiama direttamente** un adapter in uscita (es. controller che usa il repository saltando il caso d'uso).
- [ ] I DTO esterni (request/response REST, payload degli eventi) sono separati dal modello di dominio: un cambiamento al dominio non deve rompere il contratto pubblico, e viceversa.
- [ ] Gli eventi di integrazione pubblicati verso l'esterno sono mappati da eventi di dominio interni nell'adapter, non serializzati direttamente dalle entità.
- [ ] Ogni porta in uscita ha almeno un adapter di test (in-memory/fake) o è facilmente mockabile.

### Struttura
- [ ] La struttura del progetto rende visibili i confini (es. `domain/`, `application/` o `usecase/`, `adapters/in/...`, `adapters/out/...`, oppure moduli separati).
- [ ] Idealmente la regola di dipendenza è **verificata automaticamente**: ArchUnit (Java), NetArchTest (.NET), dependency-cruiser (JS/TS), import-linter (Python), regole di modulo (Gradle/Maven multi-module, Go internal packages).
- [ ] Composizione/wiring (DI) in un punto dedicato (configuration / main / composition root), non sparsa nel dominio.

## Segnali nel codice
- Cartella `domain/` con file che importano l'ORM o il client HTTP.
- Classi di servizio da 1000 righe con query, chiamate HTTP e regole di business mescolate.
- Controller che costruiscono query o pubblicano direttamente su Kafka.
- Eccezioni del driver (`SQLException`, `KafkaException`) che risalgono fino al dominio o all'API pubblica.

## Proporzionalità
L'esagonale ha un costo. Per servizi CRUD molto semplici una struttura a layer leggera è ragionevole: segnala la mancanza come 🔵/🟡 solo se il servizio contiene logica di business significativa o è destinato a crescere.
