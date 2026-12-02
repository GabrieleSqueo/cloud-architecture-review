#!/usr/bin/env python3
"""
Scanner euristico per repository a microservizi (Python 3.9+, nessuna dipendenza).

Produce una mappa rapida di: servizi, tecnologie di messaging, indizi di
outbox/saga/idempotenza/DLQ/CQRS/event sourcing per servizio, possibili database
condivisi, possibili dual write e violazioni della regola di dipendenza esagonale
(import di framework/infrastruttura nelle cartelle di dominio).

I risultati sono INDIZI da verificare leggendo il codice, non finding confermati.

Uso:
    python scan_repo.py <percorso-repo> [--json]
"""
import json
import os
import re
import sys
from collections import defaultdict

ROOT_LABEL = "(radice)"
MAX_FILE_BYTES = 512 * 1024
MAX_ITEMS = 40

SKIP_DIRS = {".git", "node_modules", "target", "build", "dist", "obj", ".venv", "venv",
             "__pycache__", ".idea", ".vscode", ".gradle", "vendor", ".next", "coverage",
             "buildSrc", ".terraform", ".mvn", "site-packages"}
CODE_EXT = {".java", ".kt", ".scala", ".cs", ".py", ".ts", ".tsx", ".js", ".mjs", ".cjs",
            ".go", ".rb", ".php"}
CONFIG_EXT = {".yml", ".yaml", ".properties", ".json", ".toml", ".conf", ".tf", ".xml",
              ".csproj", ".gradle", ".kts", ".sql", ".ini", ".cfg"}
CONFIG_NAMES_RE = re.compile(r"^(Dockerfile.*|\.env(\..+)?|docker-compose.*\.ya?ml|compose\.ya?ml)$")

BUILD_MARKERS = {"pom.xml", "build.gradle", "build.gradle.kts", "package.json", "go.mod",
                 "pyproject.toml", "setup.py", "requirements.txt", "Cargo.toml",
                 "composer.json", "Gemfile", "Dockerfile"}
BUILD_SUFFIXES = (".csproj", ".sln", ".fsproj")

TEST_PATH = re.compile(
    r"(^|/)(test|tests|__tests__|spec|specs|testing|e2e|it|integration-test|testdata)(/|$)"
    r"|(_test\.go|Tests?\.(java|kt|cs)|\.(spec|test)\.[jt]sx?|(^|/)test_[^/]*\.py|_test\.py)$",
    re.IGNORECASE)

# ---------------------------------------------------------------- messaging e pattern
MESSAGING = {
    "Kafka": r"kafka|@KafkaListener|confluent",
    "RabbitMQ": r"rabbitmq|amqplib|RabbitTemplate|@RabbitListener|\bpika\b",
    "AWS SQS/SNS": r"\bsqs\b|SqsClient|\bsns\b|SnsClient|@SqsListener",
    "AWS EventBridge": r"eventbridge|PutEvents|put_events",
    "Azure Service Bus": r"servicebus|ServiceBusClient",
    "Azure Event Hubs": r"eventhubs?\b|EventHubProducer",
    "Google Pub/Sub": r"google.cloud.pubsub|@google-cloud/pubsub|PubSubTemplate|cloud.google.com/go/pubsub",
    "NATS": r"\bnats\b|nats-io",
    "Redis Streams": r"\bxadd\b|XREADGROUP",
    "MassTransit/NServiceBus": r"MassTransit|NServiceBus",
}

PATTERNS = {
    "outbox": r"outbox",
    "cdc_debezium": r"debezium",
    "saga": r"\bsaga\b|SagaOrchestrator|@Saga\b|SagaDefinition|SagaStateMachine",
    "workflow_engine": r"io\.temporal|temporalio|go\.temporal|camunda|zeebe|stepfunctions|step-functions|sfn\b|DurableOrchestration|durabletask",
    "compensation": r"compensat",
    "idempotency": r"idempoten|processed_messages|processedmessage|\binbox\b|deduplicat|dedup_",
    "dlq": r"dead.?letter|\bdlq\b|DeadLetterPublishingRecoverer|redrive|maxDeliveryCount|maxReceiveCount",
    "circuit_breaker": r"circuit.?breaker|resilience4j|\bpolly\b|opossum|hystrix|gobreaker|pybreaker",
    "tracing": r"opentelemetry|traceparent|correlation.?id|x-request-id|micrometer.tracing|sleuth",
    "schema_registry": r"schema.?registry|\bavro\b|asyncapi|cloudevents|\.proto\b",
    "cqrs": r"\bcqrs\b|CommandHandler|QueryHandler|\bMediatR\b|ReadModel|read_model",
    "event_sourcing": r"event.?store|EventSourcingHandler|@EventSourced|KurrentDB|EventStoreDB|\bMarten\b|Eventuous|akka\.persistence|AggregateStore|eventsourcing\b",
    "optimistic_locking": r"@Version\b|\bversion\s+(int|bigint|integer)\b|expected.?version|RowVersion|ConcurrencyCheck|IsConcurrencyToken|\bETag\b|version_id_col",
    "arch_tests": r"archunit|NetArchTest|importlinter|import-linter|dependency-cruiser|depcruise|depguard|go-arch-lint|ArchRule",
    "kafka_auto_commit": r"enable[._-]auto[._-]commit\s*[:=]\s*[\"']?true|enableAutoCommit\s*[:=]\s*true",
}
PATTERN_LABELS = {
    "outbox": "Transactional outbox", "cdc_debezium": "CDC / Debezium", "saga": "Saga",
    "workflow_engine": "Workflow engine (Temporal, Camunda, Step Functions...)",
    "compensation": "Compensazioni", "idempotency": "Idempotenza / dedup",
    "dlq": "Dead letter queue", "circuit_breaker": "Circuit breaker",
    "tracing": "Tracing / correlation id", "schema_registry": "Schema / contratti degli eventi",
    "cqrs": "CQRS", "event_sourcing": "Event sourcing",
    "optimistic_locking": "Concorrenza ottimistica (version)",
    "arch_tests": "Test architetturali già presenti",
}
# Colonne della tabella per servizio
MATRIX = [("Messaging", None), ("Outbox/CDC", ("outbox", "cdc_debezium")),
          ("Idempotenza", ("idempotency",)), ("DLQ", ("dlq",)),
          ("Saga/workflow", ("saga", "workflow_engine")), ("Circuit breaker", ("circuit_breaker",)),
          ("Tracing", ("tracing",)), ("Version", ("optimistic_locking",)),
          ("Arch test", ("arch_tests",))]

# ---------------------------------------------------------------- esagonale
INFRA_IMPORTS = {
    "java": re.compile(
        r"^\s*import\s+(?:static\s+)?(org\.springframework\.(?:web|data|kafka|amqp|jdbc|http|messaging|cloud|jms)"
        r"|jakarta\.persistence|javax\.persistence|org\.hibernate|org\.apache\.kafka|com\.rabbitmq"
        r"|software\.amazon|com\.amazonaws|com\.azure|com\.google\.cloud|io\.micronaut\.(?:http|data)"
        r"|io\.quarkus|io\.vertx|javax\.ws\.rs|jakarta\.ws\.rs|org\.jooq|com\.mongodb|redis\.clients)\b"),
    "csharp": re.compile(
        r"^\s*using\s+(?:static\s+)?(Microsoft\.EntityFrameworkCore|Microsoft\.AspNetCore|Azure\.[\w.]+"
        r"|Amazon\.[\w.]+|MassTransit|NServiceBus|Confluent\.Kafka|RabbitMQ\.Client|Dapper|Npgsql"
        r"|MongoDB\.Driver|StackExchange\.Redis|System\.Data\.SqlClient|Microsoft\.Data\.SqlClient)\b"),
    "python": re.compile(
        r"^\s*(?:from|import)\s+(sqlalchemy|django|flask|fastapi|starlette|boto3|botocore|kafka|aiokafka"
        r"|confluent_kafka|pika|aio_pika|requests|httpx|aiohttp|psycopg2?|asyncpg|pymongo|motor|redis"
        r"|google\.cloud|azure|celery|pydantic_settings)(?=[.\s,]|$)"),
    "js": re.compile(
        r"(?:\bfrom\s+|\brequire\(\s*|^\s*import\s+)['\"]"
        r"(express|fastify|koa|@nestjs/[\w-]+|typeorm|@prisma/client|prisma|mongoose|sequelize|knex"
        r"|kafkajs|amqplib|@aws-sdk/[\w-]+|aws-sdk|axios|pg|mysql2?|redis|ioredis|@azure/[\w-]+"
        r"|@google-cloud/[\w-]+|node-fetch)(?:/[^'\"]*)?['\"]"),
    "go": re.compile(
        r"^\s*(?:import\s+)?(?:[\w.]+\s+)?\"(database/sql|net/http|gorm\.io/[^\"]*|cloud\.google\.com/go/[^\"]*"
        r"|github\.com/(?:segmentio/kafka-go|confluentinc/[^\"]*|aws/aws-sdk-go[^\"]*|gin-gonic/[^\"]*"
        r"|labstack/echo[^\"]*|jackc/pgx[^\"]*|redis/go-redis[^\"]*|rabbitmq/[^\"]*|IBM/sarama"
        r"|Shopify/sarama|nats-io/[^\"]*|go-chi/[^\"]*|gofiber/[^\"]*))\""),
}
LANG_BY_EXT = {".java": "java", ".kt": "java", ".cs": "csharp", ".py": "python", ".ts": "js",
               ".tsx": "js", ".js": "js", ".mjs": "js", ".cjs": "js", ".go": "go"}
ORM_ENTITY = re.compile(r"@Entity\b|@Table\(|\[Table\(|declarative_base\(|DeclarativeBase\b|@Document\b"
                        r"|models\.Model\b|@Entity\(\)")
DOMAIN_PARTS = {"domain", "core"}
ADAPTER_PARTS = {"adapter", "adapters", "infrastructure", "infra", "persistence", "api", "web", "rest"}

# ---------------------------------------------------------------- database
DB_URL = re.compile(
    r"(?:jdbc:)?(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|sqlserver|oracle:thin:@)"
    r"://[^\s\"'<>,]+", re.IGNORECASE)
DB_NAME_KEY = re.compile(r"\b(DB_NAME|DATABASE_NAME|POSTGRES_DB|MYSQL_DATABASE|MONGO_INITDB_DATABASE)"
                         r"\s*[:=]\s*[\"']?([\w.-]+)")
PLACEHOLDER_ONLY = re.compile(r"^(\$\{[^}]*\}|\$\w+|\{\{.*\}\}|%\w+%)$")
DEFAULT_PORTS = {"postgres": "5432", "postgresql": "5432", "mysql": "3306", "mariadb": "3306",
                 "mongodb": "27017", "sqlserver": "1433"}

# ---------------------------------------------------------------- dual write
STORE_CALL = re.compile(r"\.\s*(save\w*|insert\w*|persist|merge|update\w*|commit|SaveChanges\w*"
                        r"|put_item|putItem|flush)\s*\(", re.IGNORECASE)
PUBLISH_CALL = re.compile(r"\.\s*(send\w*|publish\w*|produce\w*|emit|put_events|putEvents|convertAndSend"
                          r"|Produce\w*)\s*\(")
DECLARATION = re.compile(r"\s*(async\s+def|def|func|fun|function|public|private|protected|internal)\b")
PUBLISH_CONTEXT = re.compile(r"event|message|producer|publisher|template|bus|topic|queue|kafka|rabbit"
                             r"|\bsns\b|\bsqs\b|channel|stream", re.IGNORECASE)


# ================================================================= helper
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


def rel_posix(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def is_test(rel):
    return bool(TEST_PATH.search(rel))


def find_services(root):
    """Un servizio è la cartella più esterna (sotto la radice) che contiene un file di build
    o un Dockerfile. Le sottocartelle con altri marker (moduli Maven, cartelle docker) appartengono
    al servizio che le contiene. La radice conta come servizio solo se non ce ne sono altri."""
    candidates = set()
    for dirpath, f in walk(root):
        rel = rel_posix(dirpath, root)
        if rel != "." and is_test(rel + "/"):
            continue
        if f in BUILD_MARKERS or f.endswith(BUILD_SUFFIXES):
            candidates.add(rel)
    others = sorted(c for c in candidates if c != ".")
    if not others:
        return ["."]
    services = []
    for c in others:
        if not any(c.startswith(s + "/") for s in services):
            services.append(c)
    return services


def service_of(rel, services):
    best = None
    for s in services:
        if s == "." or rel == s or rel.startswith(s + "/"):
            if best is None or len(s) > len(best):
                best = s
    return best or "."


def label(svc):
    return ROOT_LABEL if svc == "." else svc


def mask(url):
    url = re.sub(r"//[^@/\s]+@", "//***@", url)
    return re.sub(r"(?i)((?:password|pwd|secret|token)=)[^&;\s]+", r"\1***", url)


def db_identity(url):
    """Normalizza un URL di database in host:porta/nome, ignorando schema e credenziali,
    così 'jdbc:postgresql://db:5432/shop' e 'postgres://u:p@db/shop' coincidono."""
    m = re.match(r"(?i)(?:jdbc:)?([a-z+]+)://(?:[^@/]+@)?([^/;?]+)(?:[/;]([^?;&]*))?(.*)$", url)
    if not m:
        return None
    scheme, hostport, path, rest = m.groups()
    scheme = scheme.lower().split("+")[0]
    dbname = (path or "").strip("/")
    if not dbname:
        dn = re.search(r"(?i)database(?:Name)?=([^;&]+)", rest or "")
        dbname = dn.group(1) if dn else ""
    if "," in hostport:  # cluster: tieni il primo host
        hostport = hostport.split(",")[0]
    host, _, port = hostport.partition(":")
    port = port or DEFAULT_PORTS.get(scheme, "")
    return f"{host.lower()}:{port}/{dbname}" if dbname else None


# ================================================================= scan
def scan(root):
    root = os.path.abspath(root)
    services = find_services(root)
    res = {
        "root": root,
        "services": services,
        "messaging": defaultdict(set),
        "patterns": defaultdict(list),
        "per_service": defaultdict(set),
        "databases": defaultdict(lambda: {"urls": set(), "services": set()}),
        "db_names": defaultdict(set),
        "domain_infra_imports": [],
        "orm_entities_in_domain": [],
        "possible_dual_writes": [],
        "files_scanned": 0,
    }

    for dirpath, f in walk(root):
        ext = os.path.splitext(f)[1].lower()
        if ext not in CODE_EXT and ext not in CONFIG_EXT and not CONFIG_NAMES_RE.match(f):
            continue
        path = os.path.join(dirpath, f)
        rel = rel_posix(path, root)
        text = read(path)
        if not text:
            continue
        res["files_scanned"] += 1
        svc = service_of(rel, services)
        test = is_test(rel)

        # I test contano solo come prova che esistono test architetturali
        if test:
            if re.search(PATTERNS["arch_tests"], text, re.IGNORECASE):
                res["patterns"]["arch_tests"].append(rel)
                res["per_service"][svc].add("arch_tests")
            continue

        for name, rx in MESSAGING.items():
            if re.search(rx, text, re.IGNORECASE):
                res["messaging"][name].add(svc)
                res["per_service"][svc].add("messaging:" + name)
        for name, rx in PATTERNS.items():
            if re.search(rx, text, re.IGNORECASE):
                res["patterns"][name].append(rel)
                res["per_service"][svc].add(name)

        # database
        for m in DB_URL.finditer(text):
            url = m.group(0).rstrip(".,;)")
            ident = db_identity(url)
            if ident and not PLACEHOLDER_ONLY.match(url):
                res["databases"][ident]["urls"].add(mask(url))
                res["databases"][ident]["services"].add(svc)
        for m in DB_NAME_KEY.finditer(text):
            if not PLACEHOLDER_ONLY.match(m.group(2)):
                res["db_names"][m.group(2)].add(svc)

        lang = LANG_BY_EXT.get(ext)
        if not lang:
            continue
        lines = text.splitlines()

        # esagonale: import di infrastruttura dentro il dominio
        parts = [p.lower() for p in rel.split("/")[:-1]]
        in_domain = any(p in DOMAIN_PARTS or p.endswith(".domain") or p.endswith(".core") for p in parts)
        in_adapter = any(p in ADAPTER_PARTS or p.endswith((".infrastructure", ".api", ".adapters"))
                         for p in parts)
        if in_domain and not in_adapter:
            rx = INFRA_IMPORTS[lang]
            for i, line in enumerate(lines, 1):
                if rx.search(line):
                    res["domain_infra_imports"].append(f"{rel}:{i}: {line.strip()[:120]}")
            if ORM_ENTITY.search(text):
                res["orm_entities_in_domain"].append(rel)

        # dual write: scrittura su DB seguita a breve da publish, senza outbox nel file
        if not re.search(r"outbox", text, re.IGNORECASE):
            seen_pub = set()
            for i, line in enumerate(lines):
                store = STORE_CALL.search(line)
                if not store or DECLARATION.match(line):
                    continue
                for j in range(i, min(i + 8, len(lines))):
                    # sulla stessa riga conta solo un publish che viene DOPO la scrittura
                    seg = line[store.end():] if j == i else lines[j]
                    if PUBLISH_CALL.search(seg) and PUBLISH_CONTEXT.search(seg):
                        if j not in seen_pub:
                            seen_pub.add(j)
                            res["possible_dual_writes"].append(f"{rel}:{i + 1}->{j + 1}")
                        break

    # ------------------------------------------------------------ risultati
    shared = {}
    for ident, d in res["databases"].items():
        if len(d["services"]) > 1:
            shared[ident] = {"services": sorted(label(s) for s in d["services"]), "urls": sorted(d["urls"])}
    shared_names = {n: sorted(label(s) for s in v) for n, v in res["db_names"].items() if len(v) > 1}

    per_service = {}
    for s in services:
        tags = res["per_service"].get(s, set())
        per_service[label(s)] = {
            "messaging": sorted(t.split(":", 1)[1] for t in tags if t.startswith("messaging:")),
            "patterns": sorted(t for t in tags if not t.startswith("messaging:")),
        }

    return {
        "root": root,
        "files_scanned": res["files_scanned"],
        "services": [label(s) for s in services],
        "messaging": {k: sorted(label(s) for s in v) for k, v in res["messaging"].items()},
        "patterns": {k: sorted(set(v))[:15] for k, v in res["patterns"].items()},
        "per_service": per_service,
        "databases": {k: {"services": sorted(label(s) for s in d["services"]), "urls": sorted(d["urls"])}
                      for k, d in res["databases"].items()},
        "shared_databases": shared,
        "shared_database_names": shared_names,
        "domain_infra_imports": res["domain_infra_imports"][:MAX_ITEMS],
        "orm_entities_in_domain": res["orm_entities_in_domain"][:MAX_ITEMS],
        "possible_dual_writes": res["possible_dual_writes"][:MAX_ITEMS],
    }


# ================================================================= output
def print_report(r):
    print(f"# Scan di {r['root']}  ({r['files_scanned']} file analizzati)\n")

    print("## Servizi e indizi per servizio\n")
    head = ["Servizio"] + [c for c, _ in MATRIX]
    print("| " + " | ".join(head) + " |")
    print("|" + "---|" * len(head))
    for svc, d in r["per_service"].items():
        row = [svc]
        for col, keys in MATRIX:
            if keys is None:
                row.append(", ".join(d["messaging"]) or "—")
            else:
                row.append("✔" if any(k in d["patterns"] for k in keys) else "✘")
        print("| " + " | ".join(row) + " |")
    print("\n✘ = nessun indizio trovato (non significa che manchi: verifica nel codice).")
    print("Combinazioni da guardare per prime: messaging senza Outbox/CDC, messaging senza Idempotenza o DLQ.")

    print("\n## Indizi globali (file di esempio)")
    for key, text in PATTERN_LABELS.items():
        files = r["patterns"].get(key, [])
        print(f"- {'✔' if files else '✘'} {text}" + (f": {', '.join(files[:3])}" if files else ""))
    ac = r["patterns"].get("kafka_auto_commit", [])
    if ac:
        print(f"- ⚠ Kafka auto-commit attivo: {', '.join(ac[:3])} "
              "(rischioso solo con elaborazione asincrona, vedi references/events.md)")

    print("\n## Database")
    if not r["databases"]:
        print("- nessun URL di database rilevato (forse configurati via variabili d'ambiente)")
    for ident, d in r["databases"].items():
        print(f"- {ident}  ← {', '.join(d['services'])}")
    if r["shared_databases"]:
        print("\n⚠ Stesso database usato da più servizi:")
        for ident, d in r["shared_databases"].items():
            print(f"  - {ident}: {', '.join(d['services'])}  ({'; '.join(d['urls'])})")
    if r["shared_database_names"]:
        print("\nStesso nome di database in più servizi (da verificare, potrebbero essere server diversi):")
        for n, s in r["shared_database_names"].items():
            print(f"  - {n}: {', '.join(s)}")

    print("\n## Esagonale: import di infrastruttura in cartelle di dominio")
    for x in r["domain_infra_imports"] or ["nessuno rilevato"]:
        print(f"- {x}")
    if r["orm_entities_in_domain"]:
        print("\nEntità ORM dentro il dominio:")
        for x in r["orm_entities_in_domain"]:
            print(f"- {x}")

    print("\n## Possibili dual write (scrittura su DB + publish senza outbox nel file)")
    for x in r["possible_dual_writes"] or ["nessuno rilevato"]:
        print(f"- {x}")
    print("\nNota: risultati euristici (test esclusi), da confermare leggendo il codice.")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args or not os.path.isdir(args[0]):
        print(__doc__)
        sys.exit(1)
    result = scan(args[0])
    if "--json" in sys.argv:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print_report(result)
