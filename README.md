# Enterprise Data Audit

Plateforme web d'audit automatique de la qualité des données : import de sources
(CSV, Excel, PostgreSQL), profilage statistique, moteur de règles versionné,
exécution d'audits tracés, dashboard de pilotage et rapport PDF.

**Démo** : 3 fichiers CSV fournis dans `docs/samples/` pour un parcours complet
en 5 minutes (voir § Démo rapide).

---

## Sommaire

- [Pourquoi ce projet](#pourquoi-ce-projet)
- [Architecture](#architecture)
- [Stack technique](#stack-technique)
- [Installation](#installation)
- [Démo rapide](#démo-rapide)
- [Décisions de conception](#décisions-de-conception)
- [Limitations connues](#limitations-connues)
- [Tests](#tests)
- [Structure du dépôt](#structure-du-dépôt)
- [Documentation API](#documentation-api)

---

## Pourquoi ce projet

Un auditeur ou un responsable data doit pouvoir répondre à trois questions pour
un jeu de données donné :

1. **Que contiennent mes données ?** → profilage structurel et statistique.
2. **Respectent-elles les règles que je me suis fixées ?** → moteur de règles.
3. **Puis-je le prouver et suivre l'évolution ?** → traçabilité, historique, PDF.

L'outil est **orienté diagnostic et restitution**, pas ETL ni MDM. La valeur ne
réside pas dans le nombre de connecteurs, mais dans la **fiabilité du moteur
d'audit et la traçabilité des résultats** : un audit est reproductible (mêmes
données, mêmes règles versionnées → mêmes résultats).

---

## Architecture

Monolithe modulaire avec séparation stricte des responsabilités.

```
┌─────────────────────────────────────────────────────────────────┐
│  Frontend React / TypeScript (Vite, Tailwind, React Query)      │
└───────────────────────────┬─────────────────────────────────────┘
                            │ HTTP /api/*
┌───────────────────────────▼─────────────────────────────────────┐
│  API FastAPI (routers + schémas Pydantic)                       │
├─────────────────────────────────────────────────────────────────┤
│  Services applicatifs (orchestration, cas d'usage)              │
├─────────────────────────────────────────────────────────────────┤
│  Domaine (logique pure — aucun accès DB)                        │
│    • Profiling (type inference, stats, outliers, formats)      │
│    • Rule Engine (registre + 10 évaluateurs SQL DuckDB)        │
│    • Scoring (fonction pure)                                    │
├─────────────────────────────────────────────────────────────────┤
│  Infrastructure                                                 │
│    • PostgreSQL (métadonnées, résultats, anomalies)            │
│    • DuckDB + Parquet (exécution analytique hors mémoire)      │
│    • Storage fichiers (volume Docker)                           │
│    • ReportLab (PDF)                                            │
└─────────────────────────────────────────────────────────────────┘
```

**Règle de dépendance** : `api → services → domain → infrastructure`. Le domaine
ne connaît ni FastAPI ni SQLAlchemy. C'est ce qui permet de tester le scoring,
les évaluateurs et l'inférence de type **sans base de données**.

### Flux d'exécution d'un audit

```
POST /api/datasets/{id}/audits
  → création AuditRun (queued)
  → lecture des règles actives + version courante
  → pour chaque règle :
       évaluation via DuckDB sur le Parquet (hors mémoire)
       persistance AuditRuleResult + échantillon borné d'anomalies
  → calcul du score (fonction pure)
  → AuditRun complété (global_score, coverage_rate, summary.by_dimension)
```

---

## Stack technique

| Couche            | Technologie                                          | Pourquoi                                                  |
| ----------------- | ---------------------------------------------------- | --------------------------------------------------------- |
| Backend           | **FastAPI** + **Pydantic v2**                        | Typage fort, doc OpenAPI auto-générée                     |
| ORM / DB          | **SQLAlchemy 2.0** + **Alembic** + **PostgreSQL 16** | Migrations versionnées, types JSONB, UUID natif           |
| Moteur analytique | **DuckDB** sur **Parquet**                           | Exécution hors mémoire, SQL lisible, une seule dépendance |
| Ingestion         | **pandas** + **openpyxl**                            | Formats standards CSV/XLSX                                |
| Sécurité          | **Fernet** (cryptography)                            | Chiffrement des credentials PostgreSQL                    |
| PDF               | **ReportLab** (platypus)                             | Pur Python, aucune dépendance système                     |
| Frontend          | **React 18** + **TypeScript** + **Vite**             | Écosystème mature                                         |
| UI                | **Tailwind CSS** + **Recharts**                      | Rapide, lisible, pas de design system lourd               |
| State serveur     | **React Query (TanStack)**                           | Cache, invalidation, mutations typées                     |
| Client API        | **openapi-fetch** + **openapi-typescript**           | Types générés depuis OpenAPI — dérive contrôlée           |
| Infra             | **Docker Compose**                                   | Reproducible sur Windows, macOS, Linux                    |
| Tests             | **pytest** + **httpx2**                              | ~130 tests, savepoints pour isolation                     |

---

## Installation

Prérequis : **Docker Desktop** (ou Docker Engine + Compose plugin).

```bash
git clone <repo>
cd enterprise-data-audit

# 1. Configurer l'environnement
cp backend/.env.example backend/.env

# 2. Générer la clé de chiffrement Fernet (à coller dans backend/.env)
docker run --rm python:3.12-slim python -c \
  "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# 3. Démarrer les services
docker compose up --build

# 4. Appliquer les migrations
docker compose exec api alembic upgrade head
```

L'application est accessible sur :

- **Frontend** : http://localhost:5173
- **API docs (Swagger)** : http://localhost:8000/docs
- **PostgreSQL** : `localhost:5432` (user `audit`, password `audit`)

### Windows

`make` n'existe pas par défaut. Utilise les commandes `docker compose` directes
(voir `README` ci-dessus) ou un script PowerShell.

---

## Démo rapide

Parcours complet en 5 minutes avec les fichiers de `docs/samples/`.

### 1. Upload d'un CSV

`http://localhost:5173/datasets` → **Import CSV / Excel** → choisis
`docs/samples/clients.csv`.

Le dataset apparaît dans la liste. Clique dessus.

### 2. Profilage

Clique **Profile this dataset**.

La table des colonnes s'affiche avec `null_rate`, `distinct`, `outliers`,
`min`, `max`, `type_confidence`. Tu peux vérifier que :

- `email` a une colonne avec des valeurs manquantes et un format suspect.
- `montant_ttc` a 2 valeurs aberrantes détectées par IQR.
- `date_paiement` contient des dates non-ISO.

### 3. Créer des règles

Clique **New rule** et crée 4 règles :

| Type                     | Paramètres                                                        | Sévérité   |
| ------------------------ | ----------------------------------------------------------------- | ---------- |
| `completeness.not_null`  | `column=email`                                                    | `major`    |
| `validity.regex`         | `column=email`, `pattern=^[^@]+@[^@]+\.[a-z]{2,}$`                | `critical` |
| `consistency.comparison` | `left=montant_ttc`, `right=montant_ht`, `operator=>=`             | `critical` |
| `consistency.date_order` | `earlier=date_facture`, `later=date_paiement`, `allow_equal=true` | `major`    |

Le formulaire s'adapte automatiquement à chaque type : les champs (`column`,
`pattern`, `operator`…), les enums, les booléens sont générés depuis le JSON
Schema de chaque type de règle (exposé par `/api/rule-types`).

### 4. Exécuter un audit

Clique **Run audit** en bas de la page dataset. Attends ~1 s.

L'audit apparaît dans l'historique. Clique-le.

### 5. Consulter les résultats

Page `/audits/:id` : score global, taux de couverture, table des résultats.
Clique **Show** sur une règle en échec pour voir les **anomalies paginées** :
numéro de ligne, colonne, valeur détectée, valeur attendue, message.

### 6. Télécharger le PDF

Bouton **Download PDF report**. Le PDF contient : informations générales,
périmètre, méthodologie, résultats, anomalies, indicateurs, recommandations.

### 7. Dashboard

`http://localhost:5173/dashboard` : score global, scores par dimension (barres),
ranking des datasets (worst first), anomalies par sévérité, historique.

### 8. Comparaison d'audits (API)

L'API expose `GET /api/dashboard/compare/{audit_a}/{audit_b}` : delta score
global, delta par dimension, diff par règle (`added` / `removed` / `changed` /
`unchanged`). Un écran dédié dans le frontend est en roadmap.

---

## Décisions de conception

Les choix qui méritent une justification, avec leurs compromis.

### 1. Moteur de règles custom plutôt que Great Expectations

| Critère                          | Great Expectations         | Custom                             |
| -------------------------------- | -------------------------- | ---------------------------------- |
| Contrôle du modèle de résultats  | faible (Data Docs imposés) | total                              |
| Versionnement des règles en base | externe, à bricoler        | natif                              |
| Courbe d'apprentissage           | forte                      | faible (une règle = un évaluateur) |

**Choix : custom.** Registre d'évaluateurs (`EVALUATORS`) + schémas Pydantic de
params. Une règle est un `rule_type` + un `params` JSON validé. Un audit
référence une `RuleVersion` immuable, pas une règle mutable.

**Ce qu'on perd** : les ~300 expectations standard de GE. Compensé par 10
évaluateurs couvrant les 6 dimensions du MVP.

### 2. DuckDB sur Parquet plutôt que pandas en mémoire

Tout fichier importé (CSV, Excel, snapshot PostgreSQL) est converti en
**Parquet** sur disque. Le profilage et les évaluateurs utilisent **DuckDB**
directement sur le Parquet :

- **Hors mémoire** : un fichier de 200 Mo se profile avec quelques Mo de RAM.
- **Vectorisé** : agrégations en C, performant.
- **SQL lisible** : la logique d'une règle est une requête, pas un script.
- **Une seule dépendance** : pas de Spark, pas de cluster.

**Ce qu'on perd** : la flexibilité de pandas pour les règles « Python
arbitraire ». Si une règle ne s'exprime pas en SQL, on écrit un évaluateur
Python dédié.

### 3. Monolithe modulaire, pas de microservices

Projet individuel sur 14 jours. Un monolithe avec séparation **stricte** des
responsabilités (`api → services → domain → infrastructure`) donne tous les
bénéfices de la modularité sans le coût opérationnel des microservices. Un
service par domaine serait envisageable si la plateforme était distribuée.

### 4. Snapshot Parquet pour les sources PostgreSQL

Auditer une base vivante rend les audits **non reproductibles**. Chaque source
PostgreSQL est matérialisée en Parquet (`ATTACH ... TYPE POSTGRES, READ_ONLY`,
`COPY TO PARQUET`). Un dataset = un **snapshot immuable** identifié par un
**SHA-256**.

### 5. Audits synchrones, pas de BackgroundTasks

Un audit complet sur 500 k lignes × 15 règles dure ~3-5 s. En dessous du seuil
où l'asynchrone a un sens. Un `BackgroundTasks` sans file de jobs donne une
**fausse promesse** : pas de retry, pas de trace si un job échoue, perte du job
au restart d'uvicorn. Le jour où le volume augmente, on ajoutera Celery/Redis
sans toucher au service `AuditService.execute()`.

### 6. Scoring pondéré par sévérité, exposé avec la couverture

Formule :

- Poids : `critical=3`, `major=2`, `minor=1`.
- Score dimension = `100 × Σ(poids PASSED) / Σ(poids PASSED+FAILED)`.
- Score global = moyenne des scores de dimensions pondérée par le nombre de
  règles **exécutables** de chaque dimension.
- `ERROR` et `SKIPPED` exclus du score, comptés dans la **couverture**
  (`executed / total`).

**Un score doit toujours être lu avec sa couverture.** Un score de 100 sur 40 %
de couverture n'est pas un 100. L'API expose `global_score` et `coverage_rate`
côte à côte ; le front les affiche ensemble.

### 7. Versionnement immuable des règles

Un `AuditRuleResult` référence un `rule_version_id`, pas un `rule_id`. Modifier
les params d'une règle crée une nouvelle `RuleVersion` (numéro incrémenté,
`change_reason` optionnel). Un audit historique reste **interprétable** même si
la règle a changé depuis.

Modifier `name`, `severity` ou `is_active` **ne crée pas de nouvelle version** :
ces champs ne changent pas la sémantique de l'évaluation.

### 8. Anomalies = agrégat exact + échantillon borné

Une règle peut échouer sur des millions de lignes. On stocke :

- Le **compteur exact** (`rows_failed`, `failure_rate`) dans `AuditRuleResult`.
- Un **échantillon borné** (défaut 500, max 5000) d'anomalies individuelles
  dans `Anomaly`.
- Un flag `anomalies_truncated` pour signaler que la liste est incomplète.

C'est le bon compromis : la base ne gonfle pas, l'utilisateur voit les
exemples, et le compteur reste exact.

### 9. Convention `rows_checked` par type de règle

Le dénominateur de `failure_rate` est la **population évaluable**, pas le total
de lignes :

| Règle                              | `rows_checked`                               |
| ---------------------------------- | -------------------------------------------- |
| `completeness.not_null`            | total rows                                   |
| `validity.regex`                   | rows **non-NULL**                            |
| `consistency.comparison`           | rows où **les deux** colonnes sont castables |
| `consistency.conditional_required` | rows où la condition matche                  |

Pour une règle regex, « 20 % des valeurs non-NULL échouent » est plus utile que
« 10 % des lignes totales échouent ». C'est un écart assumé par rapport à Great
Expectations (qui utilise `total_rows`). `details.total_rows` est toujours
présent pour référence croisée.

---

## Limitations connues

Documentées honnêtement. Ce qui **n'est pas** implémenté aujourd'hui :

- **Mono-utilisateur** : pas d'authentification, pas d'isolation multi-tenant.
- **Audits synchrones** : au-delà de 5 M lignes, prévoir une file de jobs.
- **Pas de scheduler** : les audits sont déclenchés manuellement.
- **Pas de SSRF protection** : `POST /api/data-sources/postgres/test-connection`
  accepte n'importe quel `host:port`. En production, filtrer les plages IP
  internes (ex. bloquer `127.0.0.1` et `169.254.169.254`) et exiger une liste
  blanche.
- **Excel** : première feuille uniquement (le nom est exposé dans les
  métadonnées de l'import).
- **Inférence de type — zéros en tête** : `'00123'` est inféré `integer` et le
  zéro est perdu au stockage Parquet. La détection de ce pattern au profilage
  reste partielle (voir `SUSPICIOUS_PATTERNS['leading_zeros']`).
- **Dates non-ISO** : `'15/01/2024'` n'est **pas** inféré `date` (choix
  volontaire : une date non-ISO est une donnée _suspecte_ au profilage, pas un
  format à deviner silencieusement).
- **Pas de lineage, glossaire, workflows d'approbation** : hors périmètre MVP.
- **Comparaison d'audits — UI** : l'API existe (`/api/dashboard/compare`), pas
  l'écran frontend.
- **Pas de pagination sur `/ranking` ni `/datasets`** : `limit` paramètre côté
  ranking, mais pas de pagination complète.

---

## Tests

```bash
docker compose exec api pytest -q
# → ~130 tests
```

**Couverture par module** :

- `test_scorer.py` — fonction pure, 11 cas (pondérations, exclusions, None).
- `test_evaluators.py` — 10 évaluateurs, cas nominaux + cas limites.
- `test_rules.py` — versionnement, validation des params, colonnes inconnues.
- `test_audits.py` — orchestration, persistance, troncature, référentielle.
- `test_dashboard.py` — overview, ranking, evolution, compare.
- `test_import.py` — upload CSV, régression d'inférence de type.
- `test_profiling.py` — stats, nulls, doublons, outliers, formats suspects.
- `test_pdf_report.py` — validité PDF, cas vide, 404.

**Isolation** : la fixture `db_session` utilise
`join_transaction_mode="create_savepoint"`. Tout `session.commit()` dans un test
devient un **release de savepoint** (pas un vrai commit). La base reste propre
après `pytest`, même après plusieurs runs. Vérifié par :

```bash
docker compose exec api pytest -q
docker compose exec db psql -U audit -d audit -c "SELECT COUNT(*) FROM dataset;"
# → doit être 0
```

---

## Structure du dépôt

```
enterprise-data-audit/
├── backend/
│   ├── app/
│   │   ├── api/              # routers + schémas Pydantic
│   │   ├── core/             # config, logging, exceptions, crypto
│   │   ├── domain/           # logique pure : profiling, rules, scoring
│   │   ├── infrastructure/   # DB, connecteurs, storage, PDF
│   │   └── services/         # orchestration
│   ├── alembic/              # migrations
│   ├── tests/
│   └── pyproject.toml
├── frontend/
│   └── src/
│       ├── api/              # client + hooks + schema généré
│       ├── components/
│       └── pages/
├── docs/
│   └── samples/              # CSV de démonstration
├── docker-compose.yml
└── README.md
```

---

## Documentation API

OpenAPI générée automatiquement : **http://localhost:8000/docs**

**Endpoints principaux** :

| Groupe     | Routes                                                                                                                                                            |
| ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Datasets   | `POST /api/datasets/import`, `GET /api/datasets`, `GET /api/datasets/{id}`, `GET /api/datasets/{id}/preview`                                                      |
| Profiling  | `POST /api/datasets/{id}/profiles`, `GET /api/datasets/{id}/profiles`, `GET /api/datasets/{id}/profiles/latest`                                                   |
| Sources PG | `POST /api/data-sources/postgres/test-connection`, `POST /api/data-sources/postgres`, `GET /api/data-sources/{id}/tables`, `POST /api/data-sources/{id}/snapshot` |
| Rules      | `GET /api/rule-types`, `POST /api/datasets/{id}/rules`, `GET /api/rules/{id}`, `PATCH /api/rules/{id}`, `GET /api/rules/{id}/versions`, `DELETE /api/rules/{id}`  |
| Audits     | `POST /api/datasets/{id}/audits`, `GET /api/datasets/{id}/audits`, `GET /api/audits/{id}`, `GET /api/audits/{id}/results`, `GET /api/audits/{id}/report`          |
| Anomalies  | `GET /api/audit-results/{rid}/anomalies` (paginé)                                                                                                                 |
| Dashboard  | `GET /api/dashboard/overview`, `GET /api/dashboard/ranking`, `GET /api/dashboard/evolution/{id}`, `GET /api/dashboard/compare/{a}/{b}`                            |

---

## Licence

Projet personnel de portfolio.
