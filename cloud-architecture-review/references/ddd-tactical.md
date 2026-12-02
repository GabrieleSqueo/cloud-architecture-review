# DDD tattico: aggregati e confini di consistenza

Il modo in cui sono disegnati gli aggregati determina **dove serve una transazione e dove basta la consistenza eventuale**. Molti problemi di saga ed eventi nascono in realtà da aggregati disegnati male: troppo grandi (contesa, lock, lentezza) o troppo piccoli (invarianti che attraversano più aggregati e richiedono coordinamento).

## Concetti di riferimento
- **Aggregato**: gruppo di oggetti trattati come un'unità di consistenza, con una **radice** (aggregate root) che è l'unico punto di accesso.
- **Invariante**: regola di business che deve essere *sempre* vera (es. "il totale delle righe non supera il fido del cliente"). Le invarianti vere definiscono i confini dell'aggregato.
- **Entity** (identità) vs **Value Object** (definito dai valori, immutabile).
- **Domain event**: fatto rilevante avvenuto dentro un aggregato.
- **Domain service**: logica di dominio che non appartiene naturalmente a un singolo aggregato.

## Checklist

### Confini e regole d'oro (Vernon)
- [ ] **Una transazione modifica un solo aggregato.** Se un caso d'uso salva più aggregati nella stessa transazione, o i confini sono sbagliati, o serve consistenza eventuale tra loro (eventi/saga).
- [ ] Gli aggregati si riferiscono ad altri aggregati **per id**, non con riferimenti a oggetti (niente `order.getCustomer().getAddress()` che carica un altro aggregato).
- [ ] Gli aggregati sono **piccoli**: contengono solo ciò che serve a proteggere le invarianti. Collezioni illimitate dentro un aggregato (es. tutti gli ordini di un cliente dentro `Customer`) sono un segnale d'allarme.
- [ ] Le invarianti che attraversano aggregati sono state esplicitamente **classificate**: davvero immediate (→ ridisegnare i confini) oppure tollerano un ritardo (→ eventi/saga + eventuale compensazione).

### Collegamento con saga ed eventi
- [ ] Ogni saga esiste perché un'invariante di business attraversa **servizi** diversi, non perché un aggregato è stato spezzato senza motivo.
- [ ] Se due aggregati dello **stesso servizio** sono coordinati con una saga via broker, valuta se un domain event gestito in-process (o un unico aggregato) sia più semplice.
- [ ] Gli eventi di dominio sono emessi **dalla radice dell'aggregato** come risultato di un comportamento, non costruiti dal livello applicativo dopo aver modificato i campi.

### Modello ricco vs anemico
- [ ] La logica e le invarianti stanno **nei metodi dell'aggregato** (`order.addLine(...)`, `order.confirm()`), non in service che manipolano setter (`order.setStatus(CONFIRMED)`). Un modello anemico sposta le regole nel livello applicativo, dove vengono duplicate e aggirate.
- [ ] Le transizioni di stato sono esplicite e protette (non è possibile passare da `CANCELLED` a `SHIPPED`).
- [ ] Uso di **Value Object** per concetti con regole proprie (Money con valuta, Email, Quantity non negativa) invece di primitivi (`BigDecimal amount`, `String currency` separati).
- [ ] Nessun setter pubblico che permette di portare l'aggregato in uno stato invalido.

### Concorrenza
- [ ] Ogni aggregato ha un **controllo di concorrenza ottimistico** (version/ETag/row version). Senza, due richieste concorrenti causano lost update.
- [ ] I conflitti di versione sono gestiti (retry del comando, errore 409 esplicito), non ignorati.

### Linguaggio
- [ ] Nomi di classi, metodi ed eventi usano il **linguaggio ubiquo** del business (`ReserveStock`, non `UpdateInventoryRecord`).
- [ ] Lo stesso termine non ha significati diversi nello stesso bounded context; termini uguali in contesti diversi sono modelli diversi (il `Product` del catalogo non è il `Product` del magazzino).

## Segnali nel codice
- Metodo di application service con più `repository.save(...)` di aggregati diversi in una `@Transactional` (🟠).
- Entità con solo getter/setter e service di centinaia di righe (🟡).
- Associazioni ORM `@OneToMany`/`@ManyToOne` tra radici di aggregati diversi (🟡/🟠).
- Assenza di colonna/campo `version` sugli aggregati modificati concorrentemente (🟠, 🔴 se riguarda soldi o stock).
- `status` modificato con assegnazione diretta da più punti del codice (🟡).

## Proporzionalità
Il DDD tattico paga nei domini con regole di business ricche. Per servizi prevalentemente CRUD o di integrazione, un modello semplice è legittimo: segnala solo i problemi che portano a dati incoerenti (concorrenza, transazioni su più aggregati).
