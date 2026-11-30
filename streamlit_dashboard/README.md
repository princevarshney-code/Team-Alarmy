# Streamlit Insights Dashboard

This optional module provides read-only analytics and PDF reporting for the
existing Disaster Relief Engine FastAPI backend. It does not access SQLite
directly and does not create a second authentication system.

## Installation

Create and activate a virtual environment at the project root, for example:

```powershell
py -3.10 -m venv streamlit_dashboard\.venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\streamlit_dashboard\.venv\Scripts\Activate.ps1
python -m pip install -r streamlit_dashboard\requirements.txt
```

Keep the existing FastAPI backend running separately.

## Configuration

The dashboard defaults to `http://127.0.0.1:8000`. Set an alternative backend
before starting it:

```powershell
$env:FASTAPI_BASE_URL = "http://127.0.0.1:8000"
$env:FASTAPI_TIMEOUT_SECONDS = "20"
streamlit run streamlit_dashboard\app.py
```

Do not place passwords, JWT secrets, or API keys in source files or README
examples.

## Authentication

Use the existing login page to submit a FastAPI account username and password.
The dashboard receives the existing JWT bearer token and uses it for protected
API requests. The token is held only in Streamlit session state and is cleared
on logout or an unauthorized/expired-token response.

ADMIN, DISPATCHER, ANALYST, and VIEWER permissions remain enforced by FastAPI.
The dashboard does not add write operations or bypass role restrictions.

## Features

The dashboard provides read-only incident, resource, assignment, ingestion,
evaluation, and ADMIN audit views. Intelligence analysis is available only as an
explicit on-demand action for roles permitted by FastAPI.

The PDF report is generated only when the download button is activated. It
includes accessible API statistics and clearly marks unavailable or simulated
sections.

The PDF analytics section exports static charts from the actual API snapshot
with Plotly and Kaleido. Chart export failures are identified in the report
rather than represented as successful chart content.
