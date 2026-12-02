# Cloud Architecture Review – Skill per Claude

Una [skill per Claude](https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview) che revisiona la **progettazione** e verifica il **corretto funzionamento** di sistemi cloud-native a microservizi.

## Cosa verifica

| Area | Esempi di controlli |
|---|---|
| **Microservizi** | bounded context, database per servizio, catene sincrone, timeout/retry/circuit breaker, health check, osservabilità |
| **Saga pattern** | orchestrazione vs coreografia, compensazioni, pivot transaction, stato persistito, timeout, anomalie di isolamento |
| **Ports and Adapters** | direzione delle dipendenze, dominio senza framework, adapter sottili, DTO separati dal dominio |
| **Eventi** | transactional outbox, consumer idempotenti, DLQ, ordinamento per chiave, versioning degli schemi |
| **CQRS ed Event Sourcing** | consistenza dei read model, proiezioni ricostruibili, concorrenza ottimistica, upcasting, replay deterministico |
| **DDD tattico** | confini degli aggregati, invarianti, una transazione per aggregato, modello ricco vs anemico |

Oltre alla revisione statica, la skill **simula scenari di guasto** (crash tra scrittura e publish, messaggi duplicati o fuori ordine, compensazioni che falliscono, cambi di schema) e produce un report con finding classificati per severità (🔴 🟠 🟡 🔵) e un piano d'azione.

Per rendere la revisione permanente, **genera test architetturali** pronti per la CI sui package reali del progetto: ArchUnit (Java/Kotlin), NetArchTest (.NET), import-linter (Python), dependency-cruiser (TS/JS), depguard (Go).

## Struttura

```
cloud-architecture-review/
├── SKILL.md                         # istruzioni principali
├── references/
│   ├── microservices.md
│   ├── saga.md
│   ├── hexagonal.md
│   ├── events.md
│   ├── cqrs-event-sourcing.md
│   ├── ddd-tactical.md
│   ├── architecture-tests.md        # template dei test architetturali
│   └── report-template.md
└── scripts/
    └── scan_repo.py                 # scanner euristico del repository
```

## Installazione

**Claude.ai / app desktop**: scarica lo zip della cartella `cloud-architecture-review` e caricalo da *Impostazioni → Capabilities → Skills*.

**Claude Code**: copia la cartella in `~/.claude/skills/` (per tutti i progetti) oppure in `.claude/skills/` dentro il repository.

```bash
git clone https://github.com/GabrieleSqueo/cloud-architecture-review.git
cp -r cloud-architecture-review/cloud-architecture-review ~/.claude/skills/
```

## Utilizzo

La skill si attiva da sola quando chiedi a Claude di revisionare un'architettura. Esempi:

- "Revisiona l'architettura di questo repository a microservizi"
- "La saga di creazione ordine è progettata bene? Cosa succede se il pagamento fallisce?"
- "Il nostro order-service rispetta l'architettura esagonale? Scrivimi i test ArchUnit"
- "Ecco il diagramma del flusso eventi tra i servizi: dove possiamo perdere messaggi?"

### Scanner da riga di comando

Lo scanner funziona anche da solo (Python 3, nessuna dipendenza):

```bash
python scripts/scan_repo.py /percorso/del/repo          # report leggibile
python scripts/scan_repo.py /percorso/del/repo --json   # output strutturato
```

Individua servizi, broker, indizi di outbox/saga/idempotenza/DLQ/CQRS/event sourcing, possibili database condivisi, possibili dual write e import di framework nelle cartelle di dominio. I risultati sono **euristici**: indicano dove guardare, non sono finding confermati.

## Licenza

MIT
