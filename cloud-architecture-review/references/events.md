# Architettura a eventi

## Checklist

### Tipi di messaggio
- [ ] Distinzione chiara tra **eventi** (fatti avvenuti, al passato: `OrderPlaced`; il producer non sa chi li consuma) e **comandi** (richieste a un destinatario specifico: `ReserveStock`). Un "evento" che in realtà ordina a un servizio preciso cosa fare è un comando travestito, e crea accoppiamento nascosto.
- [ ] Distinzione tra **eventi di dominio** (interni al servizio) ed **eventi di integrazione** (contratto pubblico verso altri servizi).
- [ ] Scelta consapevole tra **event notification** (evento leggero, il consumer richiama per i dettagli) ed **event-carried state transfer** (evento con i dati necessari). Il primo reintroduce chiamate sincrone; il secondo richiede attenzione alla dimensione e alla privacy dei dati.

### Pubblicazione affidabile (lato producer)
- [ ] **Problema del dual write risolto**: scrivere sul DB e pubblicare sul broker sono due operazioni separate; se il processo muore tra le due, si perde l'evento o si pubblica un evento per un dato mai salvato. Soluzioni accettate:
  - **Transactional outbox**: l'evento è salvato in una tabella `outbox` nella stessa transazione del dato; un relay (polling o CDC, es. Debezium) lo pubblica.
  - **CDC** sulle tabelle di dominio.
  - **Event sourcing** (l'evento *è* il dato).
  - Broker/DB con transazioni che coprono entrambi (raro; verificare che sia davvero atomico).
- [ ] Publish "dopo il commit" (`@TransactionalEventListener(AFTER_COMMIT)`, hook post-commit) **non** è sufficiente: il crash tra commit e publish perde l'evento.
- [ ] Il relay dell'outbox gestisce retry e non perde eventi; la tabella outbox viene ripulita.

### Consumo affidabile (lato consumer)
- [ ] I consumer sono **idempotenti**: assumi consegna at-least-once. Tecniche: tabella di messaggi processati (inbox / dedup per message id) nella stessa transazione dell'effetto, operazioni naturalmente idempotenti (upsert, set di stato), version check.
- [ ] Commit/ack dell'offset **dopo** aver processato e salvato l'effetto, non prima (altrimenti perdita di messaggi in caso di crash).
- [ ] Con SQS/Service Bus/Pub/Sub, il **visibility timeout / lock duration / ack deadline** è più lungo del tempo massimo di elaborazione (o viene rinnovato): altrimenti il messaggio torna visibile e viene elaborato in parallelo da un'altra istanza.
- [ ] Gestione dei **poison message**: retry limitati con backoff, poi **dead letter queue**; la DLQ è monitorata e c'è una procedura di reprocessing.
- [ ] Nessuna eccezione non gestita che blocca la partizione/coda per sempre.

### Ordinamento e concorrenza
- [ ] Se l'ordine conta per un'entità, gli eventi usano una **chiave di partizione** = id dell'aggregato (Kafka key, SQS FIFO MessageGroupId, Service Bus SessionId).
- [ ] Il consumer tollera eventi fuori ordine dove l'ordine non è garantito (versione/sequence number nell'evento, scarto di eventi obsoleti).
- [ ] Il parallelismo del consumer non rompe l'ordine per chiave.

### Contratti ed evoluzione
- [ ] Gli eventi hanno uno **schema esplicito** (Avro/Protobuf/JSON Schema, AsyncAPI) e idealmente uno **schema registry**.
- [ ] Regole di **compatibilità** definite (backward/forward): aggiungere campi opzionali sì, rinominare/rimuovere campi obbligatori no senza nuova versione.
- [ ] Ogni evento ha metadati: `eventId` univoco, `eventType`, `version`, `occurredAt`, `correlationId`/`causationId`, `source`. (CloudEvents è uno standard valido.)
- [ ] Gli eventi non espongono il modello interno (entità ORM serializzate) né dati sensibili non necessari.

### Operatività
- [ ] Monitoraggio del **consumer lag** e della DLQ con alert.
- [ ] Tracing distribuito propagato negli header dei messaggi.
- [ ] Retention e possibilità di **replay** valutate (ricostruzione di proiezioni).
- [ ] Topic/code create con configurazione dichiarativa (IaC), non a mano.

## Segnali nel codice
- `repository.save(x); producer.send(event);` nello stesso metodo, senza outbox → dual write.
- `enable.auto.commit=true` in Kafka **con elaborazione asincrona** (messaggi passati a un thread pool o a un altro task e poll che continua): l'offset viene salvato prima che l'elaborazione finisca → perdita di messaggi in caso di crash. Con elaborazione sincrona nel loop di poll il client Java resta at-least-once, quindi verifica come vengono elaborati i messaggi prima di segnalarlo. Spring Kafka disattiva l'auto-commit di default e usa gli `AckMode` del container.
- Handler senza alcun controllo di duplicati che fanno `INSERT` o incrementi (`balance += amount`).
- Classi entità JPA passate direttamente al serializer del producer.
- Assenza di configurazione DLQ (`DeadLetterPublishingRecoverer`, redrive policy SQS, `maxDeliveryCount` Service Bus).
