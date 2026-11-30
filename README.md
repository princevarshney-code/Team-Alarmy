# Disaster Relief Engine

A decision-support prototype for recording incidents, viewing rescue-resource availability, and analyzing disaster reports. Its deterministic LangGraph workflow validates incidents, ranks priority, matches available resources, estimates straight-line distance, and returns dispatch recommendations. It can also ingest public external event feeds; imported observations are not verified emergency incidents, and the system does not dispatch real emergency resources.

## Technology stack

- Python 3.10+
- FastAPI and Pydantic
- SQLAlchemy with SQLite
- LangGraph (deterministic workflow; no LLM or API key required)
- Uvicorn
- Pytest and FastAPI TestClient

## Backend responsibilities

- **Ingestion adapters** fetch and normalize USGS, GDACS, NASA FIRMS, and NASA EONET records independently.
- **Incident Validation Agent** checks incident fields, supported types, coordinate ranges, and data-confidence warnings.
- **Triage Agent** computes priority from available data; unknown inputs do not become positive facts, and estimates are identified.
- **Resource Agent** matches compatible, available resources using incident coordinates and the configured service radius.
- **Routing Agent** estimates straight-line distance; it does not calculate road routes.
- **Dispatch Coordinator** returns advisory recommendations only; the separate assignment workflow stores proposals for human approval and never dispatches resources.
- **Duplicate detection** flags likely duplicate incident reports with match reasons; it does not merge or delete incident records.
- **Assignment and replanning** reserve a resource only after approval, prevent multiple committed assignments, and retain decision/replan history.
- **Scenario evaluation** computes comparative metrics from built-in simulated scenarios; it does not measure live operational outcomes.
- **LangGraph workflow** orders validation, triage, matching, routing, and the recommendation step.

## Folder structure

```text
backend/
  app/
    __init__.py
    main.py
    api/
      __init__.py
      assignments.py
      dashboard.py
      evaluation.py
      incidents.py
      ingestion.py
      intelligence.py
      resources.py
    agents.py
    assignments.py
    database/
      __init__.py
      connection.py
      models.py
      schema_updates.py
    duplicate_detection.py
    evaluation.py
    ingestion/
      config.py
      service.py
      sources.py
      types.py
    schemas/
      __init__.py
      incident.py
      intelligence.py
      ingestion.py
      operations.py
      resource.py
    workflows/
      intelligence.py
  tests/
    __init__.py
    test_api.py
    test_intelligence.py
    test_ingestion.py
    test_seed.py
  .env.example
  requirements.txt
  seed.py
README.md
```

## Installation

From the project root, create and activate a virtual environment:

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
```

Install backend dependencies:

```powershell
cd backend
python -m pip install -r requirements.txt
```

The app defaults to `sqlite:///./disaster_relief.db`, relative to the process working directory (the `backend` directory when following the run command below). To use a different database, set `DATABASE_URL` before starting the process. The application loads `backend/.env` relative to the project directory; `.env.example` documents the available settings. Existing process environment variables take precedence.

## Run the server

From the `backend` directory:

```powershell
python -m uvicorn app.main:app --reload
```

The API is served at `http://127.0.0.1:8000`. Swagger UI is at `/docs` and ReDoc at `/redoc`. Database tables are created when the application starts. Startup applies idempotent, additive SQLite schema updates for data classification, authentication/audit, duplicate tracking, assignments, decisions, and replanning; existing rows are retained, and records without known provenance default to `UNKNOWN`.

Authentication requires `JWT_SECRET_KEY` to be set to a random value of at least 32 characters. Keep it in the ignored `backend/.env` file or a protected deployment secret store; never commit it. The example below sets a one-session development key, creates the first administrator interactively, and starts the server from `backend`:

```powershell
$env:JWT_SECRET_KEY = (python -c "import secrets; print(secrets.token_urlsafe(48))")
python create_admin.py
python -m uvicorn app.main:app --reload
```

`create_admin.py` prompts for the administrator username and password, requires a 12-character minimum, and stores only an Argon2 hash. For a persistent local setup, save the generated key in `backend/.env` instead of generating a new key after each restart. In Swagger, call `POST /api/auth/login` with the administrator credentials, then use **Authorize** with the returned bearer token. Administrators create other users at `POST /api/auth/users`; public registration is not available. Access tokens expire after 30 minutes by default.

| Role | Read dashboard/incidents/resources | Create/update incidents/resources | Delete incidents/resources | Analyze intelligence | Trigger ingestion | Manage users |
|---|---|---|---|---|---|---|
| ADMIN | Yes | Yes | Yes | Yes | Yes | Yes |
| DISPATCHER | Yes | Yes | No | Yes | No | No |
| ANALYST | Yes | No | No | Yes | No | No |
| VIEWER | Yes | No | No | No | No | No |

All application data routes require authentication. `GET /`, `GET /health`, and login remain public. Authenticated read endpoints include ingestion status/source/incident views; only ADMIN can manually trigger ingestion.

### Duplicate tracking, assignments, and replanning

New incident submissions are checked against existing incidents using normalized disaster type, geographic distance, time difference, and description-token similarity. Matches are returned as duplicate flags with their score/reasons; incidents remain separate and existing ingestion source-ID and cross-provider earthquake correlation behavior is unchanged. The configurable thresholds are documented in `backend/.env.example`.

`POST /api/assignments/recommendations` creates persisted `PROPOSED` assignments with `approval_status=PENDING`; a proposal does not reserve a resource. ADMIN or DISPATCHER must explicitly approve or reject it through `POST /api/assignments/{assignment_id}/decision`. Approval reserves the resource, and a database constraint prevents it from being committed to more than one `APPROVED` or `ACTIVE` assignment. Completing or cancelling an assignment releases the resource. Assignment decisions and changes are audit logged. `/intelligence/analyze` remains an advisory analysis API; its resource recommendations are marked `ADVISORY`, not approved assignment requests.

Resource unavailability, incident severity changes with tracked proposals/commitments, and an operator-reported `BLOCKED` route can trigger replanning. Severity changes do not create assignment proposals for incidents that have no tracked assignment state; use the explicit replan endpoint when a new proposal set is desired. Previous proposals are retained in history, and replacement proposals still require approval. Route state is manually supplied (`UNKNOWN`, `CLEAR`, or `BLOCKED`); there is no live road-routing feed, and the system does not dispatch resources. Assignment create/decision/status/replan operations are limited to ADMIN and DISPATCHER; authenticated users can read assignments and replan history.

`GET /api/evaluation/scenarios` computes precision, recall, F1, resource-conflict counts, and runtime measurements for deterministic simulated flood, earthquake, and fire scenarios. The conflict measure for the existing matcher counts overlapping first-choice suggestions, not committed allocation conflicts; these scenario metrics are illustrative and are not live-response or field-performance measurements.

For local cross-origin frontends, CORS allows `localhost` and `127.0.0.1` on ports 3000 and 5173. Add the deployed frontend's exact origin to the explicit allowlist in `app/main.py` before deployment; wildcard origins are not enabled.

### External disaster-data ingestion

The ingestion scheduler starts with the API by default. It runs one background poller per configured source, uses bounded HTTP timeouts, continues if one provider fails, and stops cleanly with the FastAPI lifespan. New metadata is stored in additive `ingested_events` and `ingestion_source_states` tables; existing incidents and resources are not dropped or recreated.

Incident, resource, and source-observation responses expose a data classification: `REAL_API`, `VERIFIED_MANUAL`, `SIMULATED`, `ESTIMATED`, or `UNKNOWN`. Imported observations are `REAL_API`; this describes their origin, not the certainty of every field. Derived or unavailable fields retain their separate reported/estimated/unknown confidence metadata. API-created records default to `UNKNOWN`; manual entry alone does not establish independent verification.

Sources and default polling:

| Source | Feed | Default interval | Notes |
|---|---|---:|---|
| USGS | Worldwide magnitude 2.5+ earthquake GeoJSON, past day | 5 minutes | Earthquake magnitude provides an estimated severity; population is unknown unless separately reported. |
| GDACS | Global disaster RSS | 10 minutes | Preserves alert level, event/episode IDs, report URL, and source metadata. |
| NASA FIRMS | Worldwide VIIRS near-real-time hotspot CSV, past day | 15 minutes | Requires a free `NASA_FIRMS_MAP_KEY`. A hotspot is an unconfirmed detection, not a verified fire or emergency. |
| NASA EONET | Open natural events, v3 JSON | 15 minutes | Requests open events within the configurable recency window (30 days by default); polygon locations are marked as estimated centroids. |

The application loads `backend/.env` relative to the project directory before initializing settings. Existing process environment variables take precedence. Alternatively, set values in the process environment before launching Uvicorn. For example, in PowerShell:

```powershell
$env:DISASTER_INGESTION_ENABLED = "true"
# Optional: request a free key from NASA FIRMS and keep it out of source control.
$env:NASA_FIRMS_MAP_KEY = "<your-map-key>"
python -m uvicorn app.main:app --reload
```

`NASA_FIRMS_PRODUCT` accepts `MODIS_NRT`, `VIIRS_NOAA20_NRT`, `VIIRS_NOAA21_NRT`, or `VIIRS_SNPP_NRT`. Per-source intervals can be changed with `DISASTER_INGESTION_USGS_INTERVAL_SECONDS`, `DISASTER_INGESTION_GDACS_INTERVAL_SECONDS`, `DISASTER_INGESTION_NASA_FIRMS_INTERVAL_SECONDS`, and `DISASTER_INGESTION_NASA_EONET_INTERVAL_SECONDS`. `NASA_EONET_RECENCY_DAYS` must be a positive integer and defaults to 30; the adapter requests open events in this window and still rejects closed, undated, or stale records. Historical database rows are preserved and identified as historical or unknown rather than being deleted or labeled active. Configure nearby resource matching with the positive `DISASTER_RESOURCE_RADIUS_KM` value (default 100 km). Disable the scheduler with `DISASTER_INGESTION_ENABLED=false`. When no FIRMS key is configured, that source is explicitly reported as unconfigured and disabled; the other sources continue.

Unknown external values are recorded as unknown in source metadata and shown with per-field confidence in `/ingestion/incidents`; unknown population is returned as null rather than a factual count. Source name, event ID, source URL, and event timestamp are preserved. Validation warnings and triage reasoning distinguish source-reported and estimated values. A triage priority is unassessed when severity or urgency is unknown, and missing population or danger data does not contribute invented positive points. For transparency, USGS magnitude estimates severity as 2 below magnitude 4, 3 from 4 to below 5, 4 from 5 to below 6, and 5 at 6 or higher; GDACS alert levels map Green/Orange/Red to 2/4/5 (unknown levels use 3). EONET reports use an explicitly estimated moderate severity, and unconfirmed FIRMS hotspots use an explicitly estimated severity of 2. A header-only or empty FIRMS CSV is a valid zero-record response, not a confirmed disaster. A source's stable event ID prevents repeat inserts. Cross-source correlation is deliberately limited to earthquakes with matching magnitude, origin time within 10 minutes, and coordinates within 5 km; other nearby reports remain separate rather than being merged by location alone. Source updates refresh the corresponding imported incident and re-run analysis only when analysis inputs change. The workflow output remains a recommendation only.

`GET /ingestion/incidents` supports `disaster_type`, exact `severity`, `source`, and rectangular geographic filters (`min_latitude`, `max_latitude`, `min_longitude`, `max_longitude`; provide all four together). Resource matching uses the incident coordinates and excludes unavailable or out-of-radius resources; recommendations never dispatch resources.

The data feeds are informational and can be delayed, incomplete, revised, or unverified. Confirm conditions with responsible authorities before operational use. Attribute feed content to USGS, GDACS/European Commission Joint Research Centre, NASA FIRMS, or NASA EONET as applicable.

#### Live connectivity snapshot

The latest non-persisting live adapter probe during this audit (2026-11-28) succeeded for USGS (44 fetched and normalized) and NASA EONET (38 received, 24 normalized, 14 skipped). GDACS returned HTTP 200 with `text/html`, no redirects, and a short “Request Rejected” page rather than XML; this indicates rejection at the provider or an intervening network policy, not an XML parsing problem. NASA FIRMS was configured with the expected product and URL shape; DNS resolved, but the HTTPS connection was reset (Windows error 64) before a response. The key value was not logged. These are point-in-time network/provider results, not an availability guarantee or a successful FIRMS fetch. The adapters report failures independently; check `/ingestion/status` for current runtime health. GDACS HTML is never treated as feed data, and this README does not claim GDACS or FIRMS is currently operational.

## Seed fictional demonstration data

Optional, from `backend` only. Run only against an isolated, disposable demo database; do not use with production or existing user data:

```powershell
python seed.py
```

This inserts ten fictional incidents and fifteen fictional resources for a synthetic demo. These records are classified as `SIMULATED`. It skips records with matching demo titles/names and refreshes coordinates only for its exact `Demo ... Unit NN` resource fixtures; other resources are left unchanged. Do not use these records as real incident data.

## Run tests

From the repository root:

```powershell
python -m pytest backend\tests -q
```

Tests use isolated in-memory SQLite databases and do not clear or modify the development database.

## API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | API service information |
| GET | `/health` | Health check |
| POST | `/api/auth/login` | Exchange credentials for a time-limited bearer token |
| GET | `/api/auth/me` | Retrieve the authenticated user |
| POST | `/api/auth/users` | ADMIN: create a user |
| GET | `/api/auth/users` | ADMIN: list users |
| PATCH | `/api/auth/users/{user_id}/role` | ADMIN: change a user's role |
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
| POST | `/intelligence/analyze` | Analyze an inline incident or an existing incident ID |
| POST | `/api/assignments/recommendations` | ADMIN/DISPATCHER: persist pending assignment proposals |
| GET | `/api/assignments` | List persisted assignment proposals and decisions |
| GET | `/api/assignments/{assignment_id}` | Retrieve an assignment |
| GET | `/api/assignments/{assignment_id}/decisions` | List assignment decision history |
| POST | `/api/assignments/{assignment_id}/decision` | ADMIN/DISPATCHER: approve or reject a proposal |
| PATCH | `/api/assignments/{assignment_id}/status` | ADMIN/DISPATCHER: update assignment lifecycle status |
| PATCH | `/api/assignments/{assignment_id}/route-status` | ADMIN/DISPATCHER: record route status and replan if blocked |
| GET | `/api/assignments/replans/{incident_id}` | List replan history for an incident |
| POST | `/api/assignments/replan/{incident_id}` | ADMIN/DISPATCHER: request replanning |
| GET | `/api/evaluation/scenarios` | Compute simulated scenario evaluation metrics |
| GET | `/ingestion/status` | Scheduler state and per-source fetch/error counters |
| GET | `/ingestion/sources` | Source descriptions, configuration, docs, and polling intervals |
| POST | `/ingestion/run` | Manually poll all enabled sources once |
| GET | `/ingestion/incidents?offset=0&limit=50` | Paginated imported incidents with source attribution and saved analysis |
| GET | `/docs`, `/redoc`, `/openapi.json` | Swagger UI, ReDoc, and OpenAPI schema |

The ingestion API never exposes provider response bodies or credentials. Source errors are isolated and returned per source. Tests replace external adapters with deterministic fixtures and use in-memory SQLite; they do not call the feeds or modify the development database.

The intelligence request accepts exactly one of `incident_id` or `incident`. Invalid
incident data returns a structured validation result and stops before triage or resource
matching. Valid results include P1–P4 triage, available compatible resources ordered by
incident suitability (straight-line distance breaks ties), and a recommendation explicitly
marked as neither assigned nor dispatched.
Resource and incident records are read from the configured database.

Resource matching uses the submitted incident coordinates without a city or country
assumption. The prototype considers resources within 100 km straight-line distance to be
nearby; suitable resources farther away are not returned as local recommendations, and
the result explains when the nearest compatible available resource is outside that radius.
The radius defaults to 100 km and is configurable with `DISASTER_RESOURCE_RADIUS_KM`;
these are straight-line estimates, not road-travel routes.

## Demonstration procedure

1. Install dependencies with `python -m pip install -r requirements.txt` from `backend`.
2. From `backend`, set a random `JWT_SECRET_KEY` and run `python create_admin.py` to securely provision the first administrator.
3. Start the application with `python -m uvicorn app.main:app --reload`.
4. Open `http://127.0.0.1:8000/docs`, call `POST /api/auth/login` with the administrator credentials, and use **Authorize** with the returned bearer token.
5. Review `/ingestion/status` and `/ingestion/sources`; use `GET /api/incidents` to select an incident, then submit its ID to `POST /intelligence/analyze`.
6. Review validation warnings, triage confidence, nearby-resource distance/radius results, routing estimate, and the dispatch recommendation. Confirm the response indicates no assignment or dispatch.
7. Use `GET /ingestion/incidents` to inspect source attribution, event status, and reported/estimated/unknown field confidence. Do not use manual ingestion for a read-only demonstration: it can add newly fetched feed records to the configured database.

Example inline analysis request:

```json
{
  "incident": {
    "title": "Demo flood alert",
    "description": "Fictional rising water report",
    "disaster_type": "flood",
    "severity": 4,
    "urgency": 4,
    "vulnerability": 3,
    "latitude": 12.5,
    "longitude": 45.25,
    "people_affected": 30
  }
}
```

Incident severity, urgency, and vulnerability must be 1–5; coordinates must be within valid latitude/longitude ranges; affected people and resource capacity must be positive. Empty required text is rejected. Incident status updates accept `pending`, `in_progress`, `resolved`, or `cancelled`. Dashboard critical incidents are defined as severity 5.

### Triage scoring

- **Severity** describes impact: 1 minor/localized, 2 moderate, 3 serious, 4 severe, 5 critical/life-threatening.
- **Urgency** describes response time: 1 routine/can wait, 2 prompt, 3 urgent, 4 very urgent, 5 immediate action required.
- **Vulnerability** describes additional support needs: 1 ordinary needs, 2 some additional support, 3 moderate support, 4 high support, 5 highest support needs (for example, due to age, disability, health, or isolation).
- The score is `2 × severity + 2 × urgency + vulnerability + population points + trapped-person points + immediate-danger points`.
- Population points are 0 for 1–4 affected, 2 for 5–24, 4 for 25–99, and 6 for 100 or more. Trapped-person points are 2 per person, capped at 6. Immediate danger contributes 4 only when true and its confidence is not unknown; unknown danger adds no points and is never inferred from urgency.
- Scores map to P1 at 20+, P2 at 15–19, P3 at 10–14, and P4 below 10. P1 is highest. `recommended_severity` retains the incident's known severity value (and its reported/estimated confidence); priority is a separate assessment. If severity or urgency is unknown, priority is `UNASSESSED`.
- Disaster type selects resource compatibility; it does not add a generic triage bonus in the absence of hazard-specific impact data.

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

## Frontend operations portal

The React/Vite frontend is at the repository root and uses the existing FastAPI APIs without changing backend behavior.

1. Start the backend from `backend` as described above. The frontend expects it at `http://127.0.0.1:8000`.
2. From the repository root, install frontend dependencies and start Vite:

   ```powershell
   npm install
   npm run dev
   ```

3. Open the Vite URL shown in the terminal (normally `http://localhost:5173`) and sign in with an administrator or other account already provisioned through the backend.

Set `VITE_API_BASE_URL` in a root `.env.local` file to use another API origin. The default is `http://127.0.0.1:8000`; the backend CORS allowlist already includes Vite's local origins.

The UI follows backend authorization: only ADMIN and DISPATCHER can create/update incidents or resources and operate assignments; only ADMIN can delete records, trigger ingestion, or manage users; ADMIN, DISPATCHER, and ANALYST can run intelligence analysis; VIEWER has read-only access. The API remains authoritative for all permissions. The bearer token is kept in browser session storage and is cleared on unauthorized responses or logout.

Audit events are recorded by the backend but there is currently no audit-log read endpoint, so the Audit Logs page reports that limitation rather than showing fabricated records. Resource edits are limited to availability because that is the only resource update operation exposed by the API. User management supports create and role changes; the backend does not expose account activation changes.
