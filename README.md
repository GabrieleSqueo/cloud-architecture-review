# Cloud Architecture Review – Skill per Claude

Una [skill per Claude](https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview) che revisiona la **progettazione** e verifica il **corretto funzionamento** di sistemi cloud-native a microservizi, e lascia dietro di sé **test architetturali** da mettere in CI.

## Cosa verifica

| Area | Esempi di controlli |
|---|---|
| **Microservizi** | bounded context, database per servizio, catene sincrone, timeout coerenti, retry senza amplificazione, circuit breaker, liveness/readiness, osservabilità |
| **Saga pattern** | orchestrazione vs coreografia, compensazioni, pivot transaction, stato persistito, timeout, anomalie di isolamento |
| **Ports and Adapters** | direzione delle dipendenze, dominio senza framework, adapter sottili, DTO separati dal dominio |
| **Eventi** | transactional outbox, consumer idempotenti, DLQ, ordinamento per chiave, visibility timeout, versioning degli schemi |
| **CQRS ed Event Sourcing** | consistenza dei read model, proiezioni ricostruibili, concorrenza ottimistica, upcasting, replay deterministico, GDPR |
| **DDD tattico** | confini degli aggregati, invarianti, una transazione per aggregato, modello ricco vs anemico |

Oltre ai controlli statici, la skill **simula scenari di guasto**: crash tra scrittura e publish, messaggi duplicati o fuori ordine, compensazioni che falliscono, cambi di schema, richieste concorrenti. Produce poi un report con:
- copertura dichiarata;
- finding classificati per severità (🔴 🟠 🟡 🔵), ciascuno con lo scenario di fallimento;
- un piano d'azione.

Per rendere la revisione permanente, **genera test architetturali** sui package reali del progetto: ArchUnit (Java/Kotlin), NetArchTest (.NET), import-linter (Python), dependency-cruiser (TS/JS), depguard (Go).

## Installazione

### Claude Code (plugin)

```text
/plugin marketplace add <utente>/<repo>
/plugin install cloud-architecture-review@cloud-architecture-skills
```

Oppure copia a mano la cartella della skill:

```bash
git clone https://github.com/<utente>/<repo>.git
cp -r <repo>/cloud-architecture-review ~/.claude/skills/      # per tutti i progetti
# oppure in .claude/skills/ dentro un singolo repository
```

### App Claude (web e desktop)

Comprimi **solo** la cartella `cloud-architecture-review` (quella che contiene `SKILL.md`) in un file zip e caricala nella sezione Skills delle impostazioni di Claude. Lo zip che GitHub genera con *Code → Download ZIP* contiene l'intero repository, quindi non va bene così com'è: estrailo e comprimi solo quella cartella.

## Utilizzo

La skill si attiva da sola quando chiedi a Claude di revisionare un'architettura. Esempi:

- "Revisiona l'architettura di questo repository a microservizi"
- "La saga di creazione ordine è progettata bene? Cosa succede se il pagamento fallisce?"
- "Il nostro order-service rispetta l'architettura esagonale? Scrivimi i test ArchUnit"
- "Ecco il diagramma del flusso eventi tra i servizi: dove possiamo perdere messaggi?"

### Scanner da riga di comando

Lo scanner funziona anche da solo (Python 3.9+, nessuna dipendenza):

```bash
python cloud-architecture-review/scripts/scan_repo.py /percorso/del/repo          # report leggibile
python cloud-architecture-review/scripts/scan_repo.py /percorso/del/repo --json   # output strutturato
```

Mostra:
- una tabella per servizio: messaging, outbox/CDC, idempotenza, DLQ, saga, circuit breaker, tracing, version, test architetturali;
- i database usati da più servizi, riconosciuti anche quando gli URL sono scritti in formati diversi;
- i possibili dual write;
- gli import di infrastruttura nelle cartelle di dominio.

I file di test vengono esclusi e le credenziali negli URL mascherate. I risultati sono **euristici**: indicano dove guardare, non sono finding confermati.

## Struttura

```
.
├── .claude-plugin/marketplace.json    # installazione come plugin in Claude Code
├── .github/workflows/test.yml         # CI: test dello scanner e validazione di SKILL.md
├── cloud-architecture-review/         # la skill
│   ├── SKILL.md
│   ├── references/
│   │   ├── microservices.md
│   │   ├── saga.md
│   │   ├── hexagonal.md
│   │   ├── events.md
│   │   ├── cqrs-event-sourcing.md
│   │   ├── ddd-tactical.md
│   │   ├── architecture-tests.md
│   │   └── report-template.md
│   └── scripts/
│       └── scan_repo.py
└── tests/
    └── test_scan_repo.py
```

## Contribuire

```bash
python -m unittest discover -s tests -v
```

Se modifichi lo scanner, aggiungi un test in `tests/test_scan_repo.py`, sia per i casi che deve trovare sia per i falsi positivi che deve evitare. Se modifichi `SKILL.md`, la descrizione deve restare entro 1024 caratteri.

## Licenza

[MIT](LICENSE)
