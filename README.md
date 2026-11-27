# Disaster Relief Engine

A simulated decision-support backend for recording fictional disaster incidents, viewing rescue-resource availability, and summarizing operational data. It does not autonomously dispatch real emergency resources. LangGraph and AI-agent workflows are intentionally out of scope for Day 1.

## Technology stack

- Python 3.10+
- FastAPI and Pydantic
- SQLAlchemy with SQLite
- Uvicorn
- Pytest and FastAPI TestClient

## Folder structure

```text
backend/
  app/
    __init__.py
    main.py
    api/
      __init__.py
      dashboard.py
      incidents.py
      resources.py
    database/
      __init__.py
      connection.py
      models.py
    schemas/
      __init__.py
      incident.py
      resource.py
  tests/
    __init__.py
    test_api.py
  .env.example
  requirements.txt
  seed.py
README.md
```

## Installation

From the project root, create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install backend dependencies:

```powershell
cd backend
python -m pip install -r requirements.txt
```

The app defaults to `sqlite:///./disaster_relief.db`, relative to the backend working directory. To use a different database, set `DATABASE_URL` before starting the process. `.env.example` documents the default; the application does not load `.env` files automatically.

## Run the server

From the `backend` directory:

```powershell
uvicorn app.main:app --reload
```

The API is served at `http://127.0.0.1:8000`. Swagger UI is at `/docs` and ReDoc at `/redoc`. Database tables are created when the application starts.

## Seed fictional demonstration data

From `backend`:

```powershell
python seed.py
```

The script inserts ten fictional incidents and fifteen fictional resources. It skips records with the same demonstration titles/names, so rerunning it does not duplicate its own records. All records are synthetic examples.

## Run tests

From `backend`:

```powershell
pytest
```

Tests create an isolated in-memory SQLite database per test client and do not clear or modify the development database.

## API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/api/incidents` | Create an incident |
| GET | `/api/incidents` | List incidents |
| GET | `/api/incidents/{incident_id}` | Retrieve one incident |
| PATCH | `/api/incidents/{incident_id}` | Update status, severity, and/or urgency |
| DELETE | `/api/incidents/{incident_id}` | Delete an incident |
| POST | `/api/resources` | Create a rescue resource |
| GET | `/api/resources` | List resources |
| GET | `/api/resources/available` | List available resources |
| GET | `/api/resources/{resource_id}` | Retrieve one resource |
| PATCH | `/api/resources/{resource_id}/availability` | Change resource availability |
| DELETE | `/api/resources/{resource_id}` | Delete a resource |
| GET | `/api/dashboard/summary` | Database-backed dashboard totals |

Incident severity, urgency, and vulnerability must be 1–5; coordinates must be within valid latitude/longitude ranges; affected people and resource capacity must be positive. Empty required text is rejected. Incident status updates accept `pending`, `in_progress`, `resolved`, or `cancelled`. Dashboard critical incidents are defined as severity 5.

## Example requests

Create an incident:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/incidents `
  -ContentType "application/json" `
  -Body '{"title":"Demo access alert","description":"Fictional access issue","disaster_type":"flood","severity":4,"urgency":3,"vulnerability":2,"latitude":12.5,"longitude":45.25,"people_affected":25}'
```

Create a resource:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/resources `
  -ContentType "application/json" `
  -Body '{"name":"Demo medical team","resource_type":"medical_team","latitude":11.5,"longitude":46.25,"capacity":6,"availability":true,"capability":"First aid and triage"}'
```

Update an incident:

```powershell
Invoke-RestMethod -Method Patch -Uri http://127.0.0.1:8000/api/incidents/1 `
  -ContentType "application/json" `
  -Body '{"status":"in_progress","severity":5}'
```

Retrieve the dashboard:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/dashboard/summary
```
