# AssetGuard Design Document

## Problem statement and objectives

Building operators can have equipment inventories, sensor readings, condition
reviews and maintenance actions spread across disconnected workflows. AssetGuard
brings those records together so authorized staff can register assets, ingest
readings, review health estimates, respond to alerts and track maintenance.

The project objectives are to:

- Support building assets including chillers, pumps, generators, AHUs and
  elevators.
- Accept readings through manual entry, CSV, API and a simulator.
- Provide understandable health and failure-risk estimates and a clearly
  qualified RUL estimate.
- Connect warning and critical conditions to alerts and critical work orders.
- Give Admins, Maintenance Managers and Technicians access appropriate to their
  roles.
- Keep the default setup local and reproducible, without a paid AI service.

## System architecture

The application is a Flask app factory with feature blueprints. Browser pages
use Jinja templates, HTML and CSS; JSON ingestion and prediction endpoints share
the application and its service logic. SQLAlchemy persists application data in
SQLite by default. Sensor validation and automation run server-side. The ML
engine loads a joblib-saved scikit-learn pipeline, and ReportLab generates PDF
reports.

```mermaid
flowchart LR
    Browser["Browser<br/>Jinja, HTML, CSS, Chart.js"] --> Flask["Flask app factory<br/>feature blueprints"]
    API["API client"] --> Flask
    Flask --> Access["Authentication, roles<br/>CSRF"]
    Flask --> Services["Sensor validation<br/>prediction automation"]
    Services --> ORM["SQLAlchemy models"]
    ORM --> DB[("SQLite")]
    Services --> Model["scikit-learn Random Forest<br/>joblib pipeline"]
    Flask --> PDF["ReportLab"]
```

## Database design

The SQLAlchemy models in `app/models/` define these entities and foreign-key
relationships:

| Entity | Key fields and relationships |
|---|---|
| `users` | `id`, unique email, password hash, role and active flag. Referenced by work-order creator/assignee and alert acknowledger; also referenced by maintenance schedule creator. |
| `buildings` | `id`, optional unique building code and name. One building may have many assets; an asset may have no building. |
| `assets` | `id`, unique asset code, name, type, status and optional `building_id`. Parent of sensor readings, predictions, alerts, work orders and schedules. |
| `sensor_readings` | `id`, required `asset_id`, timestamp, condition/source and optional temperature, vibration, pressure, current, power consumption and operating hours. |
| `predictions` | `id`, required `asset_id`, prediction type/value, confidence, model version, input-feature snapshot and prediction time. |
| `alerts` | `id`, required `asset_id`, severity/status and optional `acknowledged_by_id`. Has zero or more `alert_occurrences`. |
| `alert_occurrences` | `id`, required `alert_id`, occurrence timestamp and message; records repeats without adding another active alert. |
| `work_orders` | `id`, required `asset_id` and `created_by_id`, optional `assigned_to_id`, status, priority, schedule/completion dates and work-hour/notes fields. |
| `maintenance_schedules` | `id`, required asset and creator IDs, frequency, next due date, optional last-performed date and active flag. |

Technician asset access is derived from assigned work orders; the schema has no
separate user-to-asset assignment table. Predictions and readings belong to an
asset, not directly to the user who submitted them. The README contains the
Mermaid ER diagram for these model relationships.

## Technology choices and trade-offs

| Technology | Why it is used | Trade-off |
|---|---|---|
| Python and Flask | Lightweight server-side application, app factory and domain blueprints. | Application conventions and validation must be enforced consistently by the project. |
| SQLAlchemy and SQLite | Relational models and a local database with no separate service requirement. | SQLite is convenient for local review; higher-concurrency deployments need operational evaluation. |
| Flask-Login, Werkzeug, Flask-WTF | Session authentication, password hashing and browser-form CSRF protection. | API clients use separate authenticated JSON flows and must manage credentials securely. |
| scikit-learn Random Forest | Local tabular classification, nonlinear decision boundaries and feature-importance values without external inference calls. | Performance and validity depend on representative labels; feature importance is not causality. |
| pandas, NumPy and joblib | Feature preparation, numeric handling, deterministic synthetic data and model persistence. | Preprocessing remains intentionally small; it is not a full data-quality or model-monitoring platform. |
| Jinja, CSS and Chart.js | Server-rendered pages and dashboard charts with the existing UI structure. | Complex client-side interactions are limited by the server-rendered design. |
| ReportLab | PDF generation within the application. | Report content is limited to records and calculations available in the current models. |

## Role-based access control

All restricted operations are checked on the server; hiding a link or form is
not the authorization boundary.

| Role | Main permissions |
|---|---|
| Admin | Manage users and roles; use manager-level asset, schedule, alert and work-order functions; access authorized reports and APIs. |
| Maintenance Manager | Manage assets, schedules, alerts and work-order assignment; run predictions and use authorized APIs/reports. |
| Technician | View assigned assets and work; update only their own assigned work orders; acknowledge alerts for assigned assets. Administrative fields, user management and manager-only actions are restricted. |

Browser POST forms use CSRF tokens. JSON API endpoints are CSRF-exempt and
require an authenticated Admin/Manager session or configured bearer token.
Technician access is scoped through assigned work orders. Work-order completion
does not automatically mark an asset healthy or resolve its alert.

## Business rules and edge-case handling

- Only supported asset types are accepted by server-side validation.
- Sensor values are checked for numeric, finite values and configurable,
  asset-type-specific plausibility ranges. These defaults are broad envelopes,
  not manufacturer specifications.
- A reading may omit individual measurements but must contain at least one
  measurement. Readings older than 24 hours are rejected.
- A prediction requires at least two finite measurements. If data or a saved
  model is insufficient, the reading is retained and prediction/automation
  reports a safe warning rather than inventing a prediction.
- RUL requires at least three finite sensor measurements. The estimate is
  heuristic and its recommendation is conservative guidance, not a maintenance
  guarantee.
- Warning and critical conditions create alerts; critical conditions may also
  create a work order. Existing active alerts and work orders are reused for
  the same asset/issue; alert repeats are recorded as occurrences.
- Only the latest sensor reading may update current asset status. Older
  readings cannot overwrite a newer status.
- The public health endpoint returns service status without exposing database
  exception details.

## Security implementation

- `SECRET_KEY` is required from the environment, with a minimum length and
  placeholder checks. There are no production fallback keys.
- Passwords are stored as Werkzeug password hashes, not plaintext.
- Optional `ADMIN_SETUP_KEY` and `API_AUTH_TOKEN` are environment-configured
  and validated when supplied. API bearer comparisons use constant-time
  comparison; API actions are attributed to an active Admin/Manager.
- Flask-WTF protects browser forms against CSRF. API JSON endpoints use
  authentication rather than browser CSRF tokens.
- Role checks and Technician ownership checks are implemented in route/service
  code. API errors use safe messages and appropriate status codes.
- `.env`, database files and common private-key files are excluded from Git;
  real secrets must remain outside source control.

## Testing results

The latest recorded full test run used:

```powershell
.\venv\Scripts\python.exe -m pytest -q --tb=short
```

**Result: 167 passed, 0 failed, 43 deprecation warnings.** The warnings were
reported by SQLAlchemy legacy query APIs and ReportLab's use of a deprecated
Python AST symbol. This result was recorded before the documentation-only
updates; tests were not rerun for this submission-documentation change.

## Challenges and future improvements

### Current constraints

- The included demo labels and fallback training data are synthetic; no claim
  of real-world validation can be made from their holdout score.
- The project has no equipment lifetime labels, so RUL is a probability-based
  heuristic rather than a trained survival or remaining-life model.
- Sensor plausibility envelopes are generic and require equipment-specific
  engineering review before operational use.
- `init-db` creates missing tables but does not migrate changed columns in an
  existing database.

### Future improvements

- Validate predictions against representative, correctly labeled field data
  across assets, sites and operating seasons.
- Gather maintenance outcomes and lifetime/failure-duration labels before
  evaluating a learned RUL model.
- Add explicit database migrations for schema evolution and document a tested
  upgrade/backup procedure.
- Calibrate sensor ranges and warning thresholds against manufacturer
  specifications and operational feedback.
- Add ongoing model-quality, data-drift and alert-quality monitoring before
  production deployment.
