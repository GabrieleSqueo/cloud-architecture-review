# Microservizi e decomposizione

## Checklist

### Confini dei servizi
- [ ] Ogni servizio corrisponde a un **bounded context** o a una capability di business chiara, non a un'entità tecnica (`UserService`, `AddressService`, `EmailService` come CRUD separati è un segnale di decomposizione per entità).
- [ ] Un caso d'uso tipico è gestito per lo più da **un solo servizio**. Se ogni richiesta attraversa 4-5 servizi in catena sincrona, i confini sono probabilmente sbagliati.
- [ ] Le modifiche a una feature richiedono di toccare **un solo servizio** nella maggior parte dei casi. Rilasci coordinati frequenti = monolite distribuito.

### Dati
- [ ] **Database per servizio**: nessun servizio legge o scrive le tabelle di un altro. Schemi diversi sullo stesso server sono accettabili; tabelle condivise no.
- [ ] Nessuna join cross-servizio; i dati di altri servizi arrivano via API o via eventi (read model locale / proiezione).
- [ ] Per ogni dato duplicato (proiezioni locali) è chiaro **chi è il proprietario** e come si aggiorna la copia.

### Comunicazione
- [ ] Le chiamate sincrone (REST/gRPC) sono usate per query o comandi che richiedono una risposta immediata; le reazioni a fatti avvenuti passano per eventi.
- [ ] Nessuna **catena sincrona lunga** (A→B→C→D): la disponibilità complessiva è il prodotto delle disponibilità.
- [ ] Nessuna **dipendenza ciclica** tra servizi (A chiama B e B chiama A).
- [ ] Le API sono versionate e documentate (OpenAPI, protobuf, AsyncAPI); idealmente coperte da **contract test** (Pact o simili).

### Resilienza
- [ ] Ogni chiamata remota ha **timeout** esplicito (i default delle librerie sono spesso infiniti o troppo lunghi).
- [ ] **Retry** con backoff esponenziale e jitter, solo su operazioni idempotenti (o rese tali con una idempotency key).
- [ ] I retry non si **moltiplicano tra i livelli**: 3 tentativi nel gateway × 3 nel servizio A × 3 nel servizio B = 27 chiamate sul servizio C quando è già in difficoltà. Retry in un solo livello, o con un retry budget.
- [ ] I timeout sono **coerenti lungo la catena**: il timeout del chiamante è maggiore della somma di quelli a valle, altrimenti il lavoro prosegue dopo che il chiamante ha già rinunciato.
- [ ] **Circuit breaker** e/o bulkhead sulle dipendenze critiche.
- [ ] Degrado controllato (fallback, cache) dove ha senso per il business.

### Operatività cloud
- [ ] Servizi **stateless** a livello di processo (stato in DB/cache esterna), quindi scalabili orizzontalmente.
- [ ] Configurazione da ambiente/secret manager, non hard-coded (12-factor).
- [ ] Health check distinti per **liveness** e **readiness**. La liveness **non** controlla dipendenze esterne (altrimenti un DB lento fa riavviare tutti i pod). La readiness può controllare le risorse proprie indispensabili (il proprio DB), ma non altri microservizi: se tutti i servizi dichiarano "non pronto" quando uno a valle è giù, un singolo guasto spegne l'intero sistema a cascata.
- [ ] Graceful shutdown: gestione di SIGTERM, completamento delle richieste in corso, stop del consumo dai broker prima della chiusura.
- [ ] Osservabilità: log strutturati, **correlation/trace id propagato** (OpenTelemetry), metriche RED (rate, errors, duration).
- [ ] Sicurezza tra servizi: autenticazione service-to-service (mTLS, token), nessun secret nel repo.

## Segnali nel codice
- Stessa connection string o stesso nome di database in più servizi → DB condiviso.
- Un servizio importa modelli/DTO di un altro tramite libreria condivisa contenente **logica di dominio** (le librerie condivise per contratti generati o utility tecniche sono accettabili).
- Client HTTP senza timeout configurato.
- `docker-compose`/manifest con `depends_on` che nasconde dipendenze di avvio rigide.

## Anti-pattern tipici
- **Monolite distribuito**: servizi separati ma deploy coordinato e DB condiviso.
- **Nano-servizi**: granularità così fine che il costo di rete e coordinamento supera il beneficio.
- **Entity services**: un servizio per tabella, tutta la logica in un orchestratore.
- **Chatty communication**: decine di chiamate per servire una richiesta.
