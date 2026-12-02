# Template del report

~~~~markdown
# Revisione architetturale – <nome sistema>

## Sintesi
<3-5 righe: giudizio complessivo, maturità, i 3 problemi più importanti.>

| Severità | Numero |
|---|---|
| 🔴 Critico | n |
| 🟠 Alto | n |
| 🟡 Medio | n |
| 🔵 Basso | n |

## Mappa del sistema
<Servizi e responsabilità, DB di ciascuno, broker, comunicazioni sincrone/asincrone.>

```mermaid
flowchart LR
  order[order-service] -- OrderPlaced --> broker[(Kafka)]
  broker --> payment[payment-service]
```

## Copertura
- Revisionato: <servizi, flussi, documenti effettivamente letti>
- Non revisionato: <cosa è rimasto fuori e perché>
- Assunzioni: <elenco, se ce ne sono>

## Finding

### 🔴 [F1] <titolo breve>
- **Area**: Eventi / Saga / Esagonale / Microservizi
- **Dove**: `percorso/file.ext:riga` oppure elemento del design
- **Problema**: <cosa c'è che non va>
- **Scenario di fallimento**: <sequenza concreta che porta al danno>
- **Correzione**: <cosa fare; snippet se utile>

### 🟠 [F2] ...

## Punti di forza
- ...

## Piano d'azione
1. <Azione prioritaria> – risolve F1, F3
2. ...

## Test architetturali proposti
<File di test pronto da aggiungere (ArchUnit / NetArchTest / import-linter / dependency-cruiser / depguard), con la dipendenza da installare e i finding che protegge.>
~~~~

Note:
- Numera i finding (F1, F2...) per poterli citare nel piano d'azione.
- Se un finding nasce da un'euristica dello scanner e non è stato confermato leggendo il codice, dichiaralo come "da verificare".
