"""Test dello scanner. Esecuzione dalla radice del repository:

    python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cloud-architecture-review", "scripts"))
import scan_repo  # noqa: E402


class RepoBuilder:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def add(self, rel, content=""):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return self

    def scan(self):
        return scan_repo.scan(self.root)

    def cleanup(self):
        self.tmp.cleanup()


class ScanTestCase(unittest.TestCase):
    def setUp(self):
        self.repo = RepoBuilder()

    def tearDown(self):
        self.repo.cleanup()


class TestServiceDetection(ScanTestCase):
    def test_nested_dockerfile_belongs_to_service(self):
        self.repo.add("order-service/pom.xml", "<project/>")
        self.repo.add("order-service/src/main/docker/Dockerfile", "FROM x")
        self.repo.add("payment-service/package.json", "{}")
        self.assertEqual(self.repo.scan()["services"], ["order-service", "payment-service"])

    def test_root_aggregator_is_not_a_service(self):
        self.repo.add("pom.xml", "<project/>")
        self.repo.add("a/pom.xml", "<project/>")
        self.repo.add("b/pom.xml", "<project/>")
        self.assertEqual(self.repo.scan()["services"], ["a", "b"])

    def test_single_project_is_root(self):
        self.repo.add("go.mod", "module x")
        self.assertEqual(self.repo.scan()["services"], [scan_repo.ROOT_LABEL])


class TestDatabases(ScanTestCase):
    def test_shared_database_detected_across_url_formats(self):
        self.repo.add("a/pom.xml").add("a/application.yml", "url: jdbc:postgresql://db:5432/shop\n")
        self.repo.add("b/go.mod").add("b/config.yaml", "dsn: postgres://user:pw@db/shop\n")
        shared = self.repo.scan()["shared_databases"]
        self.assertIn("db:5432/shop", shared)
        self.assertEqual(shared["db:5432/shop"]["services"], ["a", "b"])

    def test_different_databases_not_shared(self):
        self.repo.add("a/pom.xml").add("a/application.yml", "url: jdbc:postgresql://db:5432/orders\n")
        self.repo.add("b/pom.xml").add("b/application.yml", "url: jdbc:postgresql://db:5432/payments\n")
        self.assertEqual(self.repo.scan()["shared_databases"], {})

    def test_test_configs_and_placeholders_ignored(self):
        self.repo.add("a/pom.xml").add("a/src/test/resources/app.yml", "url: jdbc:postgresql://localhost/test\n")
        self.repo.add("b/pom.xml").add("b/src/test/resources/app.yml", "url: jdbc:postgresql://localhost/test\n")
        self.repo.add("a/app.properties", "spring.datasource.url=${DATABASE_URL}\n")
        self.repo.add("b/app.properties", "spring.datasource.url=${DATABASE_URL}\n")
        r = self.repo.scan()
        self.assertEqual(r["shared_databases"], {})
        self.assertEqual(r["databases"], {})

    def test_credentials_masked(self):
        self.repo.add("a/pom.xml").add("a/.env", "DATABASE_URL=postgresql://u:s3cr3t@db/x?password=abc\n")
        self.repo.add("b/pom.xml").add("b/.env", "DATABASE_URL=postgresql://v:other@db/x\n")
        dump = repr(self.repo.scan())
        self.assertNotIn("s3cr3t", dump)
        self.assertNotIn("abc", dump)
        self.assertNotIn("other", dump)


class TestHexagonal(ScanTestCase):
    def violations(self):
        return [v.split(":")[0] for v in self.repo.scan()["domain_infra_imports"]]

    def test_violations_in_each_language(self):
        self.repo.add("s/pom.xml")
        self.repo.add("s/src/main/java/x/domain/A.java", "import jakarta.persistence.Entity;\n")
        self.repo.add("s/billing/domain/b.py", "import sqlalchemy\n")
        self.repo.add("s/src/domain/c.ts", 'import { Kafka } from "kafkajs";\n')
        self.repo.add("s/internal/domain/d.go", 'package domain\nimport (\n\t"database/sql"\n)\n')
        self.repo.add("s/src/Shop.Domain/E.cs", "using Microsoft.EntityFrameworkCore;\n")
        self.assertEqual(len(self.violations()), 5)

    def test_no_false_positives_on_similar_names(self):
        self.repo.add("s/pom.xml")
        self.repo.add("s/src/main/java/x/domain/A.java", "import com.shop.domain.requests.CreateRequest;\n")
        self.repo.add("s/billing/domain/b.py", "from billing.domain.payment_requests import X\nimport dataclasses\n")
        self.repo.add("s/src/domain/c.ts", 'import { parse } from "./expression-parser";\n')
        self.repo.add("s/internal/domain/d.go", 'package domain\nimport "errors"\n')
        self.assertEqual(self.violations(), [])

    def test_adapters_may_use_frameworks(self):
        self.repo.add("s/package.json")
        self.repo.add("s/src/adapters/in/http.ts", 'import express from "express";\n')
        self.assertEqual(self.violations(), [])

    def test_orm_entity_in_domain(self):
        self.repo.add("s/pom.xml")
        self.repo.add("s/src/main/java/x/domain/A.java", "import jakarta.persistence.Entity;\n@Entity\nclass A {}\n")
        self.assertEqual(len(self.repo.scan()["orm_entities_in_domain"]), 1)


class TestDualWrite(ScanTestCase):
    JAVA = "class S {\n void p(O o) {\n  repo.save(o);\n  kafkaTemplate.send(\"t\", new OrderPlacedEvent(o));\n }\n}\n"

    def test_detected(self):
        self.repo.add("s/pom.xml").add("s/src/main/java/S.java", self.JAVA)
        self.assertEqual(self.repo.scan()["possible_dual_writes"], ["s/src/main/java/S.java:3->4"])

    def test_outbox_suppresses(self):
        self.repo.add("s/pom.xml").add("s/src/main/java/S.java", "// uses outbox\n" + self.JAVA)
        self.assertEqual(self.repo.scan()["possible_dual_writes"], [])

    def test_ignored_in_tests_and_declarations(self):
        self.repo.add("s/pyproject.toml")
        self.repo.add("s/tests/test_x.py", "session.commit()\nproducer.send('t', event)\n")
        self.repo.add("s/app/db.py", "def save_order(producer):\n    producer.send('t', event)\n")
        self.assertEqual(self.repo.scan()["possible_dual_writes"], [])

    def test_one_finding_per_publish(self):
        self.repo.add("s/pyproject.toml")
        self.repo.add("s/app/db.py", "session.add(x)\nsession.flush()\nsession.commit()\nproducer.send('t', event)\n")
        self.assertEqual(len(self.repo.scan()["possible_dual_writes"]), 1)


class TestPatterns(ScanTestCase):
    def test_maven_snapshot_and_aggregate_root_are_not_event_sourcing(self):
        self.repo.add("s/pom.xml", "<version>1.0-SNAPSHOT</version>")
        self.repo.add("s/src/Domain/Order.cs", "public class Order : AggregateRoot {}")
        self.assertNotIn("event_sourcing", self.repo.scan()["patterns"])

    def test_arch_tests_found_in_test_folder(self):
        self.repo.add("s/pom.xml")
        self.repo.add("s/src/test/java/ArchTest.java", "import com.tngtech.archunit.lang.ArchRule;\n")
        r = self.repo.scan()
        self.assertIn("arch_tests", r["patterns"])
        self.assertIn("arch_tests", r["per_service"]["s"]["patterns"])

    def test_per_service_matrix(self):
        self.repo.add("a/pom.xml").add("a/src/Pub.java", "import org.apache.kafka.clients.producer.KafkaProducer;\n// outbox relay\n")
        self.repo.add("b/pom.xml").add("b/src/Con.java", "@KafkaListener\n// idempotent consumer, dead letter\n")
        ps = self.repo.scan()["per_service"]
        self.assertEqual(ps["a"]["messaging"], ["Kafka"])
        self.assertIn("outbox", ps["a"]["patterns"])
        self.assertIn("idempotency", ps["b"]["patterns"])
        self.assertIn("dlq", ps["b"]["patterns"])
        self.assertNotIn("outbox", ps["b"]["patterns"])


class TestCli(ScanTestCase):
    def test_text_and_json_output(self):
        import io
        import json
        from contextlib import redirect_stdout
        self.repo.add("s/pom.xml")
        buf = io.StringIO()
        with redirect_stdout(buf):
            scan_repo.print_report(self.repo.scan())
        self.assertIn("| s |", buf.getvalue())
        json.dumps(self.repo.scan())  # serializzabile


if __name__ == "__main__":
    unittest.main()
