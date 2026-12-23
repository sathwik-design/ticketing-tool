# Company Helpdesk – Ticket Management (FastAPI + any SQL database)

## 1. Run locally (Windows)
1. Install Python 3.10+ (tick "Add to PATH").
2. Open this folder in Command Prompt and run: `run.bat`
   (creates a virtual env, installs packages, copies `.env.example` to `.env`, starts the server)
3. Open http://localhost:8000

Manual: `python -m venv .venv && .venv\Scripts\activate && pip install -r requirements.txt && copy .env.example .env && uvicorn app.main:app --reload`

Tables are created automatically on first start. Demo data is seeded when `SEED_DEMO=true`.

## 2. Demo logins
| Role | Email | Password |
|---|---|---|
| Admin | admin@demo.com | Admin@123 |
| IT employee | it1@demo.com / it2@demo.com | Pass@123 |
| IT manager | itmgr@demo.com | Pass@123 |
| SAP employee | sap1@demo.com | Pass@123 |
| SAP manager | sapmgr@demo.com | Pass@123 |
| Customer | cust1@demo.com / cust2@demo.com | Pass@123 |

## 3. Switch database (only `.env` changes – no code changes)
Edit `DATABASE_URL` in `.env`, restart.
- **SQLite (first test):** `sqlite:///./helpdesk.db`
- **Supabase:** use the *Session pooler* string from Project Settings > Database, written as `postgresql+psycopg://...?sslmode=require`
- **Internal PostgreSQL:** `postgresql+psycopg://user:pass@host:5432/helpdesk`
- **Internal SQL Server:** install "ODBC Driver 17/18 for SQL Server", then `mssql+pyodbc://user:pass@SERVER/helpdesk?driver=ODBC+Driver+17+for+SQL+Server`

Create an empty database first on Postgres/SQL Server; the app creates the tables. Before going live set `SEED_DEMO=false`, change `SECRET_KEY`, and delete/rename the demo users.
Moving Supabase data to the internal server: use `pg_dump` (Postgres) or re-create users via the Admin screen.

## 4. Acceptance tests from the document (AC-01 … AC-12)
- AC-02/03: log in as cust1, raise an IT ticket; it1 sees it, sap1 doesn't.
- AC-04: as sap1, open `http://localhost:8000/api/tickets/1` with the IT ticket id → 404 (enforced in the backend; see `visible()` in `app/main.py`).
- AC-05: it1 > ticket > "Assign to me".
- AC-06: it1 > Transfer to SAP with reason → sap1 sees it, it1 gets 404.
- AC-07/08: tick "Internal note" – cust1 never sees it.
- AC-09: cust2 cannot open cust1's ticket.
- AC-11: set Resolved (needs resolution text), cust1 "Reopen"; check History.
- AC-12: Admin > Deactivate a user – their next request is refused.
API docs: http://localhost:8000/docs

## 5. Go-live on Windows Server
Run `uvicorn app.main:app --host 0.0.0.0 --port 8000` as a service (NSSM), put IIS/nginx/Caddy in front for HTTPS, restrict to LAN/VPN, back up the DB and the `uploads` folder.

## 6. Not built yet (later phases)
Email notifications, SLA timers/alerts, Excel/PDF exports and the reports page, charts, audit-log viewer screen, login rate-limiting, forgot-password, customer feedback, bulk actions, Alembic migrations (use them before changing tables on a live DB).
