#!/usr/bin/env python3
"""
Scanner euristico per repository a microservizi.

Produce una mappa rapida di: servizi, tecnologie di messaging, indizi di
outbox/saga/idempotenza/DLQ, possibili database condivisi e violazioni della
regola di dipendenza esagonale (import di framework nelle cartelle di dominio).

I risultati sono INDIZI da verificare leggendo il codice, non finding confermati.

Uso:
    python scan_repo.py <percorso-repo> [--json]
"""
import json
import os
import re
import sys
from collections import defaultdict

SKIP_DIRS = {".git", "node_modules", "target", "build", "dist", "obj",
             ".venv", "venv", "__pycache__", ".idea", ".vscode", ".gradle", "vendor",
             ".next", "coverage"}
CODE_EXT = {".java", ".kt", ".scala", ".cs", ".py", ".ts", ".js", ".go", ".rb", ".php"}
CONFIG_EXT = {".yml", ".yaml", ".properties", ".json", ".env", ".toml", ".conf", ".tf", ".cjs", ".xml", ".csproj", ".gradle", ".kts", ".sql"}
MAX_FILE_BYTES = 512 * 1024

SERVICE_MARKERS = {"pom.xml", "build.gradle", "build.gradle.kts", "package.json", "go.mod",
                   "pyproject.toml", "requirements.txt", "Dockerfile", "Cargo.toml"}

MESSAGING = {
    "Kafka": r"kafka|KafkaTemplate|@KafkaListener|confluent",
    "RabbitMQ": r"rabbitmq|amqplib|RabbitTemplate|@RabbitListener|pika\b",
    "AWS SQS/SNS": r"\bsqs\b|SqsClient|\bsns\b|SnsClient|@SqsListener",
    "AWS EventBridge": r"eventbridge|PutEvents",
    "Azure Service Bus": r"servicebus|ServiceBusClient",
    "Azure Event Hubs": r"eventhub",
    "Google Pub/Sub": r"pubsub|PubSubTemplate",
    "NATS": r"\bnats\b",
    "Redis Streams": r"xadd|XREADGROUP|redis.*stream",
    "MassTransit/NServiceBus": r"MassTransit|NServiceBus",
}

PATTERNS = {
    "outbox": r"outbox",
    "cdc_debezium": r"debezium",
    "saga": r"\bsaga\b|SagaOrchestrator|StateMachine|@Saga|SagaDefinition",
    "workflow_engine": r"temporal|camunda|zeebe|step ?functions|DurableOrchestration|durable.?functions",
    "compensation": r"compensat",
    "idempotency": r"idempoten|processed_messages|inbox|dedup|messageId",
    "dlq": r"dead.?letter|\bdlq\b|DeadLetterPublishingRecoverer|redrive|maxDeliveryCount",
    "circuit_breaker": r"circuit.?breaker|resilience4j|@CircuitBreaker|polly|opossum|hystrix",
    "tracing": r"opentelemetry|traceparent|correlation.?id|x-request-id|sleuth|micrometer.tracing",
    "schema_registry": r"schema.?registry|avro|\.proto\b|asyncapi|cloudevents",
    "cqrs": r"\bcqrs\b|CommandHandler|QueryHandler|IRequestHandler|MediatR|ReadModel|read_model|Projection",
    "event_sourcing": r"event.?store|EventSourcingHandler|AggregateRoot|KurrentDB|EventStoreDB|Marten|Eventuous|akka.persistence|snapshot",
    "optimistic_locking": r"@Version\b|\bversion\b\s*(int|bigint|integer)|expected.?version|RowVersion|ConcurrencyCheck|IsRowVersion|etag",
    "arch_tests": r"archunit|NetArchTest|importlinter|import-linter|dependency-cruiser|depcruise|depguard|go-arch-lint",
    "auto_commit": r"enable\.auto\.commit\s*[:=]\s*true|enableAutoCommit\s*[:=]\s*true",
}

# Framework/infrastruttura che non dovrebbero comparire nel dominio
INFRA_IMPORTS = re.compile(
    r"^\s*(import|from|using|require\(|const .*= require\().*("
    r"springframework\.(web|data|kafka|amqp|jdbc|http)|javax\.persistence|jakarta\.persistence|"
    r"hibernate|kafka|rabbit|amqp|boto3|botocore|@aws-sdk|aws-sdk|com\.amazonaws|software\.amazon|"
    r"azure|google\.cloud|sqlalchemy|django|flask|fastapi|express|typeorm|mongoose|prisma|"
    r"sequelize|EntityFrameworkCore|Microsoft\.AspNetCore|gorm|net/http|requests|axios|"
    r"psycopg|pymongo|redis)",
    re.IGNORECASE,
)
DOMAIN_DIR = re.compile(r"(^|[\\/])(domain|core|model)([\\/]|$)", re.IGNORECASE)
ADAPTER_DIR = re.compile(r"(^|[\\/])(adapter|adapters|infrastructure|infra)([\\/]|$)", re.IGNORECASE)
ORM_ENTITY = re.compile(r"@Entity\b|@Table\(|\[Table\(|Base\s*=\s*declarative_base|@Document\b")

DB_URL = re.compile(
    r"(jdbc:[a-z]+://[^\s\"']+|(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|sqlserver)://[^\s\"']+|"
    r"(?:DB_NAME|DATABASE_NAME|POSTGRES_DB|MYSQL_DATABASE|spring\.datasource\.url)\s*[:=]\s*[^\s\"']+)",
    re.IGNORECASE,
)
DUAL_WRITE = re.compile(r"(save|insert|persist|update|commit)\w*\(.*", re.IGNORECASE)
PUBLISH = re.compile(r"\b(send|publish|produce|emit|sendMessage|PutEvents)\w*\(", re.IGNORECASE)


def walk(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for f in filenames:
            yield dirpath, f


def read(path):
    try:
        if os.path.getsize(path) > MAX_FILE_BYTES:
            return ""
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            return fh.read()
    except OSError:
        return ""


def find_services(root):
    """Una cartella è un servizio se contiene un marker di build e non è la root di un monorepo
    che a sua volta contiene altri servizi."""
    candidates = set()
    for dirpath, f in walk(root):
        if f in SERVICE_MARKERS:
            candidates.add(os.path.relpath(dirpath, root))
    # tieni le cartelle più profonde (servizi), scarta i genitori che contengono altri candidati
    services = []
    for c in sorted(candidates):
        children = [o for o in candidates if o != c and (c == "." or o.startswith(c + os.sep))]
        if not children:
            services.append(c)
    return services or ["."]


def service_of(rel, services):
    best = "."
    for s in services:
        if s == "." or rel == s or rel.startswith(s + os.sep):
            if len(s) > len(best) or best == ".":
                best = s
    return best


def scan(root):
    root = os.path.abspath(root)
    services = find_services(root)
    res = {
        "root": root,
        "services": services,
        "messaging": defaultdict(set),
        "patterns": defaultdict(list),
        "databases": defaultdict(set),
        "domain_infra_imports": [],
        "orm_entities_in_domain": [],
        "possible_dual_writes": [],
        "files_scanned": 0,
    }

    for dirpath, f in walk(root):
        ext = os.path.splitext(f)[1].lower()
        if ext not in CODE_EXT and ext not in CONFIG_EXT and f not in {"Dockerfile", "docker-compose.yml"}:
            continue
        path = os.path.join(dirpath, f)
        rel = os.path.relpath(path, root)
        text = read(path)
        if not text:
            continue
        res["files_scanned"] += 1
        svc = service_of(rel, services)

        for name, rx in MESSAGING.items():
            if re.search(rx, text, re.IGNORECASE):
                res["messaging"][name].add(svc)
        for name, rx in PATTERNS.items():
            if re.search(rx, text, re.IGNORECASE):
                res["patterns"][name].append(rel)

        for m in DB_URL.finditer(text):
            val = m.group(0)
            if not re.match(r"(jdbc:|[a-z+]+://)", val, re.IGNORECASE):
                val = re.split(r"\s*[:=]\s*", val, maxsplit=1)[1]  # "CHIAVE=valore" -> valore
            val = re.sub(r"//[^@/]+@", "//***@", val)  # nasconde credenziali
            res["databases"][val.rstrip(",;")].add(svc)

        if ext in CODE_EXT and DOMAIN_DIR.search(rel) and not ADAPTER_DIR.search(rel):
            for i, line in enumerate(text.splitlines(), 1):
                if INFRA_IMPORTS.search(line):
                    res["domain_infra_imports"].append(f"{rel}:{i}: {line.strip()[:120]}")
            if ORM_ENTITY.search(text):
                res["orm_entities_in_domain"].append(rel)

        # dual write: salvataggio e publish entro poche righe, nessun riferimento a outbox nel file
        if ext in CODE_EXT and not re.search(r"outbox", text, re.IGNORECASE):
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if DUAL_WRITE.search(line) and not PUBLISH.search(line):
                    window = lines[i + 1:i + 8]
                    for j, nxt in enumerate(window, i + 2):
                        if PUBLISH.search(nxt) and re.search(r"event|message|producer|publisher|template|bus|topic|queue",
                                                             nxt, re.IGNORECASE):
                            res["possible_dual_writes"].append(f"{rel}:{i + 1}->{j}")
                            break

    # DB usati da più servizi
    res["shared_databases"] = {db: sorted(s) for db, s in res["databases"].items() if len(s) > 1}
    res["messaging"] = {k: sorted(v) for k, v in res["messaging"].items()}
    res["patterns"] = {k: sorted(set(v))[:15] for k, v in res["patterns"].items()}
    res["databases"] = {k: sorted(v) for k, v in res["databases"].items()}
    for k in ("domain_infra_imports", "orm_entities_in_domain", "possible_dual_writes"):
        res[k] = res[k][:40]
    return res


def print_report(r):
    print(f"# Scan di {r['root']}  ({r['files_scanned']} file analizzati)\n")
    print("## Servizi individuati")
    for s in r["services"]:
        print(f"- {s}")
    print("\n## Messaging")
    if r["messaging"]:
        for k, v in r["messaging"].items():
            print(f"- {k}: {', '.join(v)}")
    else:
        print("- nessuna tecnologia di messaging rilevata")
    print("\n## Indizi di pattern (file di esempio)")
    labels = {
        "outbox": "Transactional outbox", "cdc_debezium": "CDC / Debezium", "saga": "Saga",
        "workflow_engine": "Workflow engine", "compensation": "Compensazioni",
        "idempotency": "Idempotenza / dedup", "dlq": "Dead letter queue",
        "circuit_breaker": "Circuit breaker", "tracing": "Tracing / correlation id",
        "schema_registry": "Schema / contratti eventi", "cqrs": "CQRS",
        "event_sourcing": "Event sourcing", "optimistic_locking": "Concorrenza ottimistica (version)",
        "arch_tests": "Test architetturali già presenti", "auto_commit": "Kafka auto-commit attivo",
    }
    for key, label in labels.items():
        files = r["patterns"].get(key, [])
        mark = "✔" if files else "✘"
        if key == "auto_commit":
            mark = "⚠" if files else "✔"
        print(f"- {mark} {label}" + (f": {', '.join(files[:3])}" if files else ""))
    print("\n## Database")
    for db, svcs in r["databases"].items():
        print(f"- {db}  ← {', '.join(svcs)}")
    if r["shared_databases"]:
        print("\n⚠ Possibili database condivisi tra servizi:")
        for db, svcs in r["shared_databases"].items():
            print(f"  - {db}: {', '.join(svcs)}")
    print("\n## Esagonale: import di infrastruttura in cartelle di dominio")
    for x in r["domain_infra_imports"] or ["nessuno rilevato"]:
        print(f"- {x}")
    if r["orm_entities_in_domain"]:
        print("\nEntità ORM dentro il dominio:")
        for x in r["orm_entities_in_domain"]:
            print(f"- {x}")
    print("\n## Possibili dual write (salvataggio + publish senza outbox)")
    for x in r["possible_dual_writes"] or ["nessuno rilevato"]:
        print(f"- {x}")
    print("\nNota: risultati euristici, da confermare leggendo il codice.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    result = scan(sys.argv[1])
    if "--json" in sys.argv:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print_report(result)
