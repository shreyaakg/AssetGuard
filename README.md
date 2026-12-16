# AssetGuard

AssetGuard is a Flask application for building-asset inventory, sensor ingestion,
predictive health monitoring, alerts, maintenance work orders and PDF reporting.
It uses SQLite by default and has no external AI-service dependency.

## Problem statement

Building operators often manage equipment condition, sensor data and maintenance
actions across separate records and workflows. AssetGuard brings asset
registration, readings, health predictions, alerts and maintenance follow-up
together so authorized staff can review current conditions and act from one
application. Predictions support maintenance decisions; they do not replace
equipment inspections or manufacturer guidance.

## Features

- Role-aware sign-in for Admin, Maintenance Manager and Technician.
- Asset and building management; supported asset types are Chiller, Pump,
  Generator, AHU and Elevator.
- Manual, CSV, authenticated API and simulator sensor ingestion.
- Random Forest failure-risk estimates, explanations, health scores and
  recommendations; Remaining Useful Life is explicitly a heuristic estimate.
- Automated warning/critical alerts, critical work orders and repeated-alert
  occurrence tracking.
- Dashboard charts, building summaries, maintenance schedules and PDF reports.

## Submission documents

- [Design document](docs/DESIGN_DOCUMENT.md): architecture, data model,
  permissions, business rules, security and test results.
- [AI model notes](docs/AI_MODEL_NOTES.md): model workflow, evaluation,
  synthetic-data caveats and RUL heuristic.

## Architecture and technology

- **Python 3.11+** provides the application runtime and ecosystem for the
  server-side application and data tools.
- **Flask** provides a small application-factory architecture with feature
  blueprints, keeping routes grouped by domain without a heavyweight framework.
- **Jinja, HTML and CSS** render the existing server-side pages and responsive
  dashboard; **Chart.js** supplies dashboard visualizations in the browser.
- **SQLAlchemy and SQLite** provide relational models and a simple local
  database that can be initialized without a separate database service.
- **Flask-Login, Werkzeug and Flask-WTF** provide session authentication,
  password hashing and browser-form CSRF protection.
- **pandas and NumPy** support feature/data handling; **scikit-learn** provides
  the local Random Forest classifier, and **joblib** saves and loads its model
  without a paid AI service.
- **ReportLab** generates PDF reports directly in the application.

### Architecture diagram

```mermaid
flowchart LR
    Browser["Browser UI<br/>Jinja, HTML, CSS, Chart.js"] -->|Forms and pages| Flask["Flask app factory<br/>feature blueprints"]
    Client["API client"] -->|JSON + session or bearer token| Flask
    Flask --> Auth["Authentication, roles<br/>and CSRF"]
    Flask --> Domain["Sensor validation<br/>predictions and automation"]
    Domain --> ORM["SQLAlchemy models"]
    ORM --> SQLite[("SQLite database")]
    Domain --> ML["scikit-learn ML engine<br/>health, failure risk, RUL estimate"]
    ML --> Model[("joblib model file")]
    Flask --> PDF["ReportLab PDF reports"]
```

### Database ER diagram

This diagram reflects the foreign keys and relationships in the SQLAlchemy
models under `app/models/`. A building is optional for an asset; assignment of
a work order and alert acknowledgment are also optional. Technicians' asset
access is derived from their assigned work orders rather than a separate
asset-assignment table.

```mermaid
erDiagram
    USERS {
        int id PK
        string full_name
        string email UK
        string password_hash
        string role
        boolean is_active
    }
    BUILDINGS {
        int id PK
        string building_name
        string building_code UK
    }
    ASSETS {
        int id PK
        string asset_code UK
        string asset_name
        string asset_type
        string operating_status
        int building_id FK
    }
    SENSOR_READINGS {
        int id PK
        int asset_id FK
        datetime timestamp
        float temperature
        float vibration
        float pressure
        float current
        float power_consumption
        float operating_hours
    }
    PREDICTIONS {
        int id PK
        int asset_id FK
        string prediction_type
        float predicted_value
        json input_features
    }
    ALERTS {
        int id PK
        int asset_id FK
        int acknowledged_by_id FK
        string severity
        string status
    }
    ALERT_OCCURRENCES {
        int id PK
        int alert_id FK
        datetime occurred_at
        string message
    }
    WORK_ORDERS {
        int id PK
        int asset_id FK
        int assigned_to_id FK
        int created_by_id FK
        string status
        string priority
    }
    MAINTENANCE_SCHEDULES {
        int id PK
        int asset_id FK
        int created_by_id FK
        date next_due
        string frequency
    }

    BUILDINGS o|--o{ ASSETS : contains
    ASSETS ||--o{ SENSOR_READINGS : records
    ASSETS ||--o{ PREDICTIONS : has
    ASSETS ||--o{ ALERTS : raises
    ALERTS ||--o{ ALERT_OCCURRENCES : groups
    USERS o|--o{ ALERTS : acknowledges
    ASSETS ||--o{ WORK_ORDERS : receives
    USERS o|--o{ WORK_ORDERS : assigned_to
    USERS ||--o{ WORK_ORDERS : created_by
    ASSETS ||--o{ MAINTENANCE_SCHEDULES : schedules
    USERS ||--o{ MAINTENANCE_SCHEDULES : created_by
```

## Installation and secure configuration

In PowerShell from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print('SECRET_KEY=' + secrets.token_hex(32))"
python -c "import secrets; print('ADMIN_SETUP_KEY=' + secrets.token_urlsafe(32))"
python -c "import secrets; print('API_AUTH_TOKEN=' + secrets.token_urlsafe(32))"
```

Put each generated value into the corresponding `.env` entry. Do not use the
example placeholders. `SECRET_KEY` is required at startup and must be at least
32 characters. `ADMIN_SETUP_KEY` and `API_AUTH_TOKEN` are optional for startup,
but each must be at least 32 characters when set. Do not commit `.env`; the
repository ignores it along with SQLite files and common private-key formats.
Rotate a key if it has ever been exposed outside the machine.

Configuration variables:

| Variable | Required | Purpose |
|---|---:|---|
| `SECRET_KEY` | Yes | Flask session and CSRF signing key |
| `ADMIN_SETUP_KEY` | For web setup | One-time Admin setup route; no default key is accepted |
| `API_AUTH_TOKEN` | For bearer API access | Secret token bound to an active Admin/Manager operator |
| `DATABASE_URL` | No | SQLAlchemy SQLite URL; defaults to `sqlite:///assetguard.db` in the instance folder |
| `MODEL_DIR` | No | Saved model directory; defaults to `app/ml/models` |
| `ITEMS_PER_PAGE` | No | Pagination size; defaults to `20` |
| `SENSOR_RANGES_JSON` | No | Optional per-asset-type numeric range overrides; defaults to `{}` |
| `FLASK_APP` | CLI convenience | Defaults through `run.py` in the supplied environment file |
| `FLASK_ENV` | CLI convenience | Selects development configuration |

`SENSOR_RANGES_JSON` accepts an object keyed by the exact asset type. Each
measurement override is `[minimum, maximum]`, in the units listed in Sensor
validation below. Example:

```text
{"Chiller":{"temperature":[-15,110],"vibration":[0,25]}}
```

## Database initialization and demonstration data

Initialize tables without deleting or resetting existing records:

```powershell
.\.venv\Scripts\flask.exe --app run.py init-db
```

This command is additive and idempotent. It creates missing tables, including
the alert-occurrence table, but does not drop tables, rewrite records or migrate
unrelated existing columns.

Create a first Admin interactively (password input is hidden and never stored
in the repository):

```powershell
.\.venv\Scripts\flask.exe --app run.py create-admin
```

For a reviewer/demo database, run:

```powershell
.\.venv\Scripts\flask.exe --app run.py seed-demo
```

The seed is idempotent and only adds missing records. It creates demo Admin,
Maintenance Manager and Technician accounts with randomly generated passwords;
new credentials are printed once in the command output. Save them securely.
It adds a demonstration building, healthy/warning/critical assets and sensor
readings, plus an example critical alert and assigned work order. It does not
alter existing accounts, reset data or overwrite a database.

The reserved demo login identifiers are:

| Role | Demo email |
|---|---|
| Admin | `demo-admin@example.invalid` |
| Maintenance Manager | `demo-manager@example.invalid` |
| Technician | `demo-technician@example.invalid` |

For a fresh, isolated reviewer database, set `DATABASE_URL` in the local `.env`
to a new SQLite filename (for example `sqlite:///assetguard-review.db`), then
run `init-db` and `seed-demo` as above. The seed command prints a random
password for each account it creates; it does not print or reset passwords for
accounts that already exist. Store the generated values privately. If a
generated password is lost, use a fresh disposable demo database rather than
resetting or deleting an existing development database. The example emails
above are identifiers only, not usable credentials.

The web `/auth/setup-admin` route is also one-time and requires a separately
configured `ADMIN_SETUP_KEY`; it is unavailable when that key is unset. Do not
use a predictable or shared setup key.

## Run the application

```powershell
.\.venv\Scripts\flask.exe --app run.py run
```

Open `http://127.0.0.1:5000`. Public self-registration creates Technician
accounts only. Admins can create and manage roles from **Users**; Maintenance
Managers manage assets, schedules and work-order assignments.

## ML training and evaluation

Training is explicit:

```powershell
.\.venv\Scripts\python.exe -m app.ml.train_model
```

The trainer uses labeled database readings only when there are at least 20
usable labeled examples and at least four examples per class. Otherwise it uses
a deterministic, labeled synthetic dataset. It uses a stratified train/test
split and reports the measured holdout accuracy, sample counts and data source;
the prediction page and reports also label synthetic evaluation.

Synthetic holdout accuracy is **not real-world equipment validation**. It must
not be presented as field performance. Accuracy varies if training data or
the split changes; use the trainer's actual output for the run being reported.
The deterministic synthetic run verified during this implementation measured
**100.0% accuracy on 150 synthetic holdout samples** (450 synthetic training
samples). This score reflects only the generated dataset and is not evidence of
real equipment performance.
The model file is generated under `MODEL_DIR` and is ignored by Git.

RUL is a planning heuristic, not learned lifetime prediction: estimated days
are `365 × (1 − failure probability)`. It requires at least three finite sensor
measurements, and its recommendation thresholds are documented in
`app/ml/engine.py`. Equipment lifetime labels are not available in the included
demo data.

## Sensor validation and automation

The broad default plausibility ranges are configured per asset type in
`app/sensors/validation.py` (not manufacturer operating limits):

| Measurement | Units | Example default envelope |
|---|---|---|
| Temperature | °C | Asset-type dependent, approximately −20 to 80–160 |
| Vibration | mm/s | 0 to 30/50 |
| Pressure | kPa | 0 to 100/5000 |
| Current | A | 0 to 500/3000 |
| Power consumption | kW | 0 to 3000/10000 |
| Operating hours | hours | 0 to 1,000,000 |

Missing fields are allowed, but each reading needs at least one measurement.
Non-finite, malformed and out-of-range values are rejected. Readings older than
24 hours are rejected; new assets and insufficient histories are retained
safely without an ML prediction. Warning alerts and critical alerts/work orders
are deduplicated while active; repeated occurrences are recorded against the
existing alert.

## API

`GET /api/health` is public and returns service status only; database exception
details are logged server-side, not exposed.

Sensor ingestion and prediction endpoints require an authenticated Admin or
Maintenance Manager session. API clients may instead send:

```text
Authorization: Bearer <API_AUTH_TOKEN>
```

The token is configured in `.env`; it is bound to an active Admin/Manager
operator for audit attribution. Browser forms use CSRF tokens; JSON API
endpoints are CSRF-exempt and must use session authentication or the bearer
token. Do not put credentials in URLs or logs.

### Ingest sensor readings

`POST /sensors/api/ingest` accepts one JSON object or a list of objects:

```json
{
  "asset_id": 1,
  "temperature": 22.5,
  "vibration": 0.8,
  "pressure": 450,
  "current": 35,
  "power_consumption": 18.5,
  "operating_hours": 1200
}
```

Use `Content-Type: application/json`. `201` means at least one reading was
saved; `400` means none were accepted; `401` means unauthenticated; `403`
means the role is not permitted; `415` means the content type is unsupported.
Partial batch validation details appear in `errors`.

### Predict from sensor features

`POST /predictions/api/predict` accepts a JSON object with at least two finite
sensor measurements using the same measurement keys. A valid prediction returns
the health score, failure probability, explanation, model metadata and synthetic
or real training-data label. Invalid feature values return `400`.

Success responses contain `success: true` and a `data` object. Errors contain
`success: false` and an `error` object with a stable `code` and safe `message`.

## Tests

Tests use in-memory SQLite and do not modify the development database:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

Recorded full-suite result: **167 passed, 0 failed** (43 deprecation warnings), run with
`.\venv\Scripts\python.exe -m pytest -q --tb=short`. That result reflects the
test run performed before the current documentation-only update; the suite was
not rerun for this README change.

## Assumptions and known limitations

- Sensor plausibility limits are broad defaults, not certified operating limits;
  operators should configure ranges from equipment documentation.
- Sensor readings more than 24 hours old are rejected by ingestion. Missing
  individual measurements and insufficient history are supported, but reduce
  what can be predicted.
- The included model's fallback evaluation data is synthetic. Synthetic test
  accuracy is not evidence of field accuracy; validating it requires
  representative, correctly labeled equipment data.
- RUL is a simple probability-based heuristic because the project has no
  equipment lifetime/failure-duration labels. It is an estimate, not a
  maintenance guarantee.
- Demo readings and credentials are for isolated demonstration only. Do not
  expose demo accounts or the development server in production.
- SQLite is the default local store. The documented `init-db` command creates
  missing tables but does not migrate existing table columns; use a backed-up,
  dedicated database when testing schema changes.

## Troubleshooting and known limitations

- If startup reports a missing/weak `SECRET_KEY`, generate a new random value
  and update the local `.env`.
- If web Admin setup is disabled, configure `ADMIN_SETUP_KEY` or use the
  interactive `create-admin` command.
- If an API bearer token is rejected, check that it is configured and that at
  least one active Admin or Maintenance Manager exists.
- Run `init-db` for missing tables. The command intentionally does not rewrite
  existing table schemas or delete records.
- `SENSOR_RANGES_JSON` must be valid JSON and must use supported asset-type and
  measurement names.
- Synthetic model accuracy is not proof of real equipment performance.
- Sensor plausibility envelopes are broad defaults; configure them against
  manufacturer specifications before production use.
- Historical maintenance records are limited to data represented by the
  current work-order and schedule models.
