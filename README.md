# AssetGuard

Predictive maintenance and asset management platform built with Flask.

## Database

AssetGuard uses **SQLite** (via SQLAlchemy). No database server is required.

The database file is stored in the Flask **instance folder**:

```
instance/assetguard.db
```

The `DATABASE_URL` defaults to `sqlite:///assetguard.db`, which Flask resolves
relative to the instance folder automatically.

## Quick Start

```powershell
# 1. Create and activate a virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy environment file
Copy-Item .env.example .env

# 4. Initialise migrations (first time only)
flask db init

# 5. Generate and apply migrations
flask db migrate -m "initial schema"
flask db upgrade

# 6. Run the application
flask run
```

## Health Check

```
GET /api/health
```

Returns `200 OK` with database status when the SQLite connection is healthy.

## Environment Variables

| Variable       | Default                    | Description                        |
|----------------|----------------------------|------------------------------------|
| `SECRET_KEY`   | `dev-secret-key-…`         | Flask secret key                   |
| `DATABASE_URL` | `sqlite:///assetguard.db`  | SQLAlchemy database URI            |
| `MODEL_DIR`    | `app/ml/models`            | Directory for ML model files       |
| `ITEMS_PER_PAGE` | `20`                     | Pagination page size               |

## Running Tests

```powershell
pytest
```

Tests use an in-memory SQLite database (`sqlite:///:memory:`) automatically.
