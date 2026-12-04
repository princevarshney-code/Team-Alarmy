# Disaster Relief Engine

Disaster Relief Engine is an academic decision-support prototype for incident
validation, priority assessment, resource visibility, ingestion of external
disaster observations, assignment recommendations, and operator approval
tracking.

The system does **not** autonomously dispatch real emergency vehicles or
personnel. Assignment actions are tracked by the application, but real-world
resource deployment requires independent human authorization and operational
systems. The project is not certified or suitable for operational emergency
response.

## Technology

- Python and FastAPI
- Pydantic request and response schemas
- SQLAlchemy
- SQLite for local persistence
- LangGraph for the deterministic incident-analysis workflow
- PyJWT and Argon2 password hashing
- pytest and FastAPI TestClient
- React and Vite
- Axios, React Router, Recharts, and Leaflet
- npm and Vite build tooling

SQLite is used for this local academic prototype. It is not presented as a
production-grade resilience or scalability solution.

## Architecture

```text
React/Vite frontend
        |
        | HTTP with bearer-token authentication
        v
FastAPI API routes
        |
        | validation, triage, matching, workflows, assignment logic
        v
SQLite database through SQLAlchemy
```

The LangGraph intelligence workflow is ordered as follows:

1. Incident validation
2. Triage and priority scoring
3. Compatible available-resource matching
4. Straight-line distance/routing estimates
5. Advisory dispatch recommendation

Invalid incident data stops the workflow at validation. Valid analysis results
are advisory only and are not assignments.

Human approval remains separate from analysis. An authorized operator creates
a proposed assignment, then another ADMIN or DISPATCHER approves or rejects the
proposal. Approval reserves/commits the resource within the application.
COMPLETED or CANCELLED assignments release the resource. Rejected proposals do
not reserve it.

## Main modules

- Incident creation, filtering, updates, deletion, validation, and duplicate
  flagging
- Rescue-resource CRUD and availability management
- Dashboard database summaries
- LangGraph triage, matching, distance estimates, and recommendation analysis
- Assignment proposal, approval/rejection, lifecycle status, route status,
  replanning, and replan history
- Resource reservation and prevention of one resource being committed to
  multiple assignments
- External-source ingestion for USGS, GDACS, NASA FIRMS, and NASA EONET
- Duplicate incident flagging based on disaster type, distance, time, and
  description similarity
- Simulated scenario evaluation metrics
- Audit-log persistence and ADMIN audit-log viewing
- React operational pages for login, dashboard, incidents, resources,
  intelligence, assignments, ingestion, evaluation, audit logs, and users

## Authentication and roles

The first account is created interactively with `backend/create_admin.py`.
Other accounts are created by an ADMIN through the API or the Users page.
There is no public registration endpoint.

Login returns a short-lived JWT bearer token. Protected requests send it in the
`Authorization: Bearer <token>` header. The access-token lifetime defaults to
30 minutes and is configurable with `JWT_ACCESS_TOKEN_MINUTES`.

Passwords are hashed with Argon2. `JWT_SECRET_KEY` must be a private random
secret of at least 32 characters.

| Role | Read | Create/update incidents/resources | Delete records | Intelligence | Assignments | Ingestion | Users/audit |
|---|---|---|---|---|---|---|---|
| ADMIN | Yes | Yes | Yes | Yes | Operate | Trigger | Yes |
| DISPATCHER | Yes | Incidents/resources | No | Yes | Operate | No | No |
| ANALYST | Yes | No | No | Yes | Read only | No | No |
| VIEWER | Yes | No | No | No | Read only | No | No |

Assignment approval, rejection, lifecycle changes, route status, and replanning
are limited to ADMIN and DISPATCHER roles. Intelligence access is limited to
ADMIN, DISPATCHER, and ANALYST.

## Database

The SQLite database stores users, incidents, resources, ingestion metadata,
assignment proposals and decisions, replan history, audit records, and duplicate
matches. It is initialized and updated additively when the FastAPI lifespan
starts. Existing database files are not replaced by normal application startup.

The default database URL is:

```text
sqlite:///./disaster_relief.db
```

This is a development/demo database location relative to the backend process
working directory.

Database migrations in this project are idempotent, additive schema updates.
The repository may contain pre-existing database files for demonstration or
historical state. Do not submit or rebuild them as sample credentials or source
code data.

## External data ingestion

The ingestion scheduler is optional and runs while the API is active. Sources
are polled independently, and failure in one source does not stop the others.
Runtime status and safe error summaries are available through
`/ingestion/status`.

| Source | Implemented feed |
|---|---|
| USGS | Magnitude 2.5+ earthquake GeoJSON from the past day |
| GDACS | Global disaster alert RSS |
| NASA FIRMS | Worldwide near-real-time satellite hotspot CSV |
| NASA EONET | Open natural-event reports from the NASA EONET v3 API |

Provider availability, response format, connectivity, and data completeness may
change without notice. GDACS HTML responses or FIRMS network/configuration
failures are reported as source errors, not converted into incident evidence.
An empty, header-only FIRMS CSV is a valid zero-record result. No adapter
guarantees that a provider will always work.

USGS, GDACS, NASA FIRMS, and NASA EONET observations are classified as
`REAL_API`. `REAL_API` identifies origin; it does not certify that every
reported field is independently verified.

## Data provenance

The implementation defines these classifications:

- `REAL_API`: obtained from an external provider adapter
- `VERIFIED_MANUAL`: a manually supplied verified record
- `SIMULATED`: fictional or scenario data
- `ESTIMATED`: a derived or estimated value
- `UNKNOWN`: provenance or confidence is not known

The seed script creates fictional demo records as `SIMULATED`. API-created
records default to `UNKNOWN` unless another classification is supplied.
Missing or unavailable values remain unknown rather than being invented.

## Triage and resource matching

Triage uses severity, urgency, and vulnerability plus optional affected-person,
trapped-person, and immediate-danger fields:

- Score = `2 × severity + 2 × urgency + vulnerability + population points +
  trapped-person points + immediate-danger points`
- P1: 20 or more
- P2: 15–19
- P3: 10–14
- P4: below 10

If severity or urgency is unknown, priority is `UNASSESSED`.

Resource matching considers type compatibility, availability, and coordinate
proximity. The default nearby radius is 100 km and can be configured with
`DISASTER_RESOURCE_RADIUS_KM`. Distance is calculated as straight-line haversine
distance. It is not road navigation and must not be described as actual travel
time or driving route distance.

## Duplicate detection

New incident submissions are compared with existing incidents using normalized
disaster type, straight-line distance, time difference, and description
similarity. A likely match is persisted as a duplicate flag with a reason and
scores. The implementation does not automatically merge or delete incidents.

## Assignment and replanning behavior

Assignment proposals are persisted with `PENDING` approval. Approval:

- re-checks incident/resource availability and compatibility
- prevents the resource being committed to a second active assignment
- records the approving operator and audit event

Rejection records the decision without reservation. A route with status
`BLOCKED`, unavailable resources, incident severity changes, or an explicit
operator replan request can create replacement proposals. Replan history is
retained, and replacement proposals still require approval.

Route status is manually supplied as `UNKNOWN`, `CLEAR`, or `BLOCKED`; the
prototype has no live road-routing feed and does not dispatch resources.

## Evaluation

The evaluation endpoint computes precision, recall, F1, resource conflict
counts, runtime measurements, and replanning metrics for built-in simulated
flood, earthquake, and fire scenarios.

These are simulated test results only. They are not measurements of real-world
response effectiveness or field performance.

## Audit logging

The backend records supported administrative and assignment operations in audit
tables. Only ADMIN users can read the `/api/audit-logs` endpoint. The React
Audit Logs page displays those persisted records.

## Safety limitations

- This is an academic decision-support prototype.
- It does not autonomously dispatch real emergency vehicles or personnel.
- Human approval is required for stored assignment proposals.
- Simulated data is not proof of real-world effectiveness.
- Straight-line distance is not actual road travel time or route distance.
- External observations may be incomplete, delayed, revised, or unverified.
- The system is not certified for operational emergency response.

## Windows setup

Run PowerShell commands from the repository root unless a command says to change
directory.

### 1. Create and activate a Python virtual environment

```powershell
py -3.10 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

The project does not require a virtual environment, but it is recommended.

### 2. Install backend dependencies

```powershell
cd backend
python -m pip install -r requirements.txt
```

### 3. Configure private settings

Copy the backend example, then edit only the private `.env` copy:

```powershell
Copy-Item .env.example .env
```

Set `JWT_SECRET_KEY` to a private random value of at least 32 characters:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Do not paste real secrets into README files or source control. Optional NASA
FIRMS ingestion requires a private `NASA_FIRMS_MAP_KEY`. The root
`.env.example` contains only the frontend API URL example.

### 4. Create the first administrator

```powershell
python create_admin.py
```

Enter a username matching `3-64` letters, digits, `.`, `_`, or `-` characters.
Enter and confirm a password with at least 12 characters. The password is stored
as an Argon2 hash.

### 5. Start FastAPI

From `backend`:

```powershell
python -m uvicorn app.main:app --reload
```

Open Swagger at `http://127.0.0.1:8000/docs`, ReDoc at
`http://127.0.0.1:8000/redoc`, and the health endpoint at
`http://127.0.0.1:8000/health`.

### 6. Install and start the frontend

Open a second PowerShell window at the repository root:

```powershell
npm install
npm run dev
```

Open the Vite URL shown by the terminal, normally
`http://127.0.0.1:5173`.

To use a different API URL, copy or create the private root
`.env.local` example as needed:

```powershell
Copy-Item .env.example .env.local
```

The frontend default remains `http://127.0.0.1:8000`.

## Vercel deployment

Deploy the frontend and backend as separate Vercel projects. The backend
project's root directory must be `backend`, which contains `index.py` exporting
the FastAPI application and `requirements.txt`.

Configure these production environment variables:

| Project | Variable | Value |
|---|---|---|
| Frontend | `VITE_API_BASE_URL` | `https://disaster-relief-backend.vercel.app` |
| Backend | `FRONTEND_ORIGINS` | `https://disaster-relief-frontend-pearl.vercel.app` |
| Backend | `DATABASE_URL` | Neon PostgreSQL connection string, including `sslmode=require` |
| Backend | `JWT_SECRET_KEY` | Private random value of at least 32 characters |

`VITE_API_BASE_URL` is embedded during the frontend build, so redeploy the
frontend after changing it. `FRONTEND_ORIGINS` is a comma-separated exact-origin
allowlist; do not include a trailing slash. Redeploy the backend after changing
it or the backend CORS configuration. `JWT_ACCESS_TOKEN_MINUTES` is optional
and defaults to 30.

## Tests and build

Backend tests use isolated in-memory databases and test JWT settings. Run from
the repository root:

```powershell
python -m pytest backend\tests -q
```

Build the frontend from the repository root:

```powershell
npm run build
```

The build output is generated in `dist/` and is not source code.

## API examples

Login:

```powershell
$body = '{"username":"<your-admin-username>","password":"<your-private-password>"}'
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/auth/login" `
  -ContentType "application/json" -Body $body
```

Swagger's **Authorize** control accepts the returned bearer token.

Common route groups include:

- `/api/auth`
- `/api/incidents`
- `/api/resources`
- `/api/dashboard`
- `/intelligence`
- `/api/assignments`
- `/api/evaluation`
- `/ingestion`
- `/api/audit-logs`

## Repository contents

```text
backend/
  app/
    api/
    auth/
    database/
    ingestion/
    schemas/
    workflows/
  tests/
  create_admin.py
  requirements.txt
  seed.py
src/
  components/
  context/
  hooks/
  layouts/
  pages/
  services/
  utils/
index.html
package.json
package-lock.json
vite.config.js
README.md
.env.example
backend/.env.example
```

## Data and submission caution

## Optional Streamlit analytics dashboard

The repository also includes a separate read-only Streamlit insights and PDF
reporting module in [`streamlit_dashboard/`](streamlit_dashboard/). It uses the
existing FastAPI endpoints and bearer-token authentication. It does not replace
the React frontend or access the SQLite database directly.

Do not submit real `.env` files, JWT secrets, NASA API keys, passwords, SQLite
database files, database backups, virtual environments, dependencies, build
output, Git metadata, caches, or temporary archives. Use only safe example
configuration files.
