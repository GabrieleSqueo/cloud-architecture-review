# Generazione di test architetturali (fitness functions)

Un report viene letto una volta; un test in CI protegge l'architettura per sempre. Quando la revisione riguarda codice, **proponi i test architetturali che renderebbero impossibile reintrodurre i problemi trovati**, adattati alla struttura reale del progetto (nomi di package/cartelle effettivi, non quelli di esempio).

## Come procedere
1. Ricava dal codice i nomi reali dei layer (es. `com.shop.order.domain`, `src/order/core`, `internal/domain`).
2. Verifica se esiste già uno strumento di test architetturale (lo scanner lo segnala come `arch_tests`). Se c'è, estendi quello.
3. Scegli le regole dalla lista sotto in base ai finding: ogni finding strutturale dovrebbe avere una regola corrispondente.
4. Scrivi il file di test completo, pronto da aggiungere, più le istruzioni per la dipendenza da aggiungere (Maven/Gradle/NuGet/pip/npm).
5. Se il codice attuale viola le regole, dillo: il test fallirà finché non si corregge. In alternativa suggerisci di introdurlo con un meccanismo di "baseline" (es. ArchUnit `FreezingArchRule`) per bloccare solo le **nuove** violazioni.

## Regole tipiche

| Regola | Protegge da |
|---|---|
| Il dominio non dipende da adapter/infrastructure/application | Violazione esagonale |
| Il dominio non dipende da framework (Spring web/data, JPA, Kafka, SDK cloud, ORM) | Dominio accoppiato alla tecnologia |
| Gli adapter in ingresso non dipendono dagli adapter in uscita | Controller che saltano i casi d'uso |
| Le porte sono interfacce e risiedono nel nucleo | Porte definite dal lato sbagliato |
| Nessun ciclo tra package/moduli | Accoppiamento circolare |
| Un servizio/modulo non importa codice interno di un altro | Monolite distribuito, confini violati |
| Classi `*Event` di integrazione stanno in un package di contratti | Eventi che espongono il modello interno |
| Le entità ORM non stanno nel dominio | Dominio vincolato allo schema DB |

## Template per linguaggio

### Java / Kotlin – ArchUnit
Dipendenza: `com.tngtech.archunit:archunit-junit5` (scope test).

```java
@AnalyzeClasses(packages = "com.shop.order", importOptions = ImportOption.DoNotIncludeTests.class)
class HexagonalArchitectureTest {

    @ArchTest
    static final ArchRule onion = Architectures.onionArchitecture()
            .domainModels("..domain.model..")
            .domainServices("..domain.service..")
            .applicationServices("..application..")
            .adapter("rest", "..adapters.in.rest..")
            .adapter("messaging", "..adapters.in.messaging..", "..adapters.out.messaging..")
            .adapter("persistence", "..adapters.out.persistence..");

    @ArchTest
    static final ArchRule domainIsFrameworkFree = noClasses()
            .that().resideInAPackage("..domain..")
            .should().dependOnClassesThat().resideInAnyPackage(
                    "org.springframework..", "jakarta.persistence..", "javax.persistence..",
                    "org.hibernate..", "org.apache.kafka..", "software.amazon..", "com.azure..")
            .because("il dominio deve restare indipendente dalla tecnologia");

    @ArchTest
    static final ArchRule noCycles = slices().matching("com.shop.order.(*)..").should().beFreeOfCycles();
}
```
Se la struttura è a layer semplici, usa `layeredArchitecture().consideringOnlyDependenciesInLayers()`.

### C# / .NET – NetArchTest
Dipendenza: `NetArchTest.Rules`.

```csharp
public class ArchitectureTests
{
    private static readonly Assembly Domain = typeof(Order).Assembly;

    [Fact]
    public void Domain_should_not_depend_on_infrastructure()
    {
        var result = Types.InAssembly(Domain)
            .ShouldNot().HaveDependencyOnAny(
                "Microsoft.EntityFrameworkCore", "Microsoft.AspNetCore",
                "Azure.Messaging", "MassTransit", "Shop.Order.Infrastructure", "Shop.Order.Api")
            .GetResult();
        Assert.True(result.IsSuccessful,
            string.Join(", ", result.FailingTypeNames ?? Array.Empty<string>()));
    }
}
```
In .NET la separazione in **progetti** distinti (Domain, Application, Infrastructure, Api) con riferimenti a senso unico è già una forte garanzia: verifica i `<ProjectReference>`.

### Python – import-linter
Dipendenza: `import-linter`. Configurazione in `pyproject.toml` (o `.importlinter`), esecuzione con `lint-imports` in CI.

```toml
[tool.importlinter]
root_package = "order_service"
include_external_packages = true   # necessario per vietare pacchetti esterni (sqlalchemy, fastapi...)

[[tool.importlinter.contracts]]
name = "Architettura esagonale"
type = "layers"
layers = [
    "order_service.adapters",
    "order_service.application",
    "order_service.domain",
]

[[tool.importlinter.contracts]]
name = "Dominio senza framework"
type = "forbidden"
source_modules = ["order_service.domain"]
forbidden_modules = ["sqlalchemy", "fastapi", "django", "boto3", "kafka", "aiokafka", "requests"]
```

### TypeScript / JavaScript – dependency-cruiser
Dipendenza: `dependency-cruiser` (dev). File `.dependency-cruiser.cjs`, esecuzione con `npx depcruise src`.

```js
module.exports = {
  forbidden: [
    {
      name: "domain-no-outer-layers",
      severity: "error",
      from: { path: "^src/domain" },
      to: { path: "^src/(application|adapters|infrastructure)" },
    },
    {
      name: "domain-no-frameworks",
      severity: "error",
      from: { path: "^src/domain" },
      to: { path: "node_modules/(express|@nestjs|typeorm|prisma|mongoose|kafkajs|@aws-sdk)" },
    },
    {
      name: "in-adapters-not-to-out-adapters",
      severity: "error",
      from: { path: "^src/adapters/in" },
      to: { path: "^src/adapters/out" },
    },
    { name: "no-circular", severity: "error", from: {}, to: { circular: true } },
  ],
  options: { doNotFollow: { path: "node_modules" }, tsConfig: { fileName: "tsconfig.json" } },
};
```

### Go
Usa i package `internal/` per impedire import tra servizi e uno strumento come `go-arch-lint` o `depguard` (golangci-lint):

```yaml
# .golangci.yml (formato golangci-lint v2; nella v1 la sezione si chiama `linters-settings`)
version: "2"
linters:
  enable: [depguard]
  settings:
    depguard:
      rules:
        domain:
          files: ["**/internal/domain/**/*.go"]
          deny:
            - pkg: "database/sql"
              desc: "il dominio non accede al DB"
            - pkg: "net/http"
              desc: "il dominio non dipende dal trasporto"
            - pkg: "github.com/segmentio/kafka-go"
              desc: "il dominio non conosce il broker"
```

## Inserimento in CI
I test ArchUnit e NetArchTest girano con la normale suite di test (`mvn test`, `gradle test`, `dotnet test`). Per gli altri strumenti aggiungi un passo dedicato alla pipeline: `lint-imports`, `npx depcruise src --config .dependency-cruiser.cjs`, `golangci-lint run`. Indica all'utente il comando esatto per la sua pipeline.

## Oltre la struttura
Se emergono finding su eventi e saga, proponi anche test di comportamento mirati (non solo architetturali):
- **Idempotenza**: consegnare due volte lo stesso messaggio al consumer e verificare un solo effetto.
- **Compensazione**: far fallire il passo N della saga e verificare che i passi precedenti siano compensati.
- **Outbox**: verificare che, se la transazione fallisce, nessun messaggio venga pubblicato (e viceversa).
- **Contract test** (Pact o schema registry con compatibilità in CI) tra producer e consumer.
Con Testcontainers si possono avviare broker e DB reali nei test di integrazione.
