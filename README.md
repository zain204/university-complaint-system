# Campus Complaint & Maintenance Management System

## Local PostgreSQL setup on Windows

Open PowerShell in the project folder and install the dependencies.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

With the PostgreSQL service running, open the project's `.env` and replace the value of `PGPASSWORD` with your PostgreSQL password. If the file is missing, create it with these settings.

```dotenv
PGHOST=localhost
PGPORT=5432
PGUSER=postgres
PGDATABASE=campus_complaints
PGPASSWORD=replace_with_your_postgresql_password
PG_DUMP="C:/Program Files/PostgreSQL/18/bin/pg_dump.exe"
```

Use quotes for passwords that contain whitespace or `#`. If PostgreSQL is installed elsewhere, update `PG_DUMP` or put the matching `pg_dump.exe` on `PATH` and omit that setting. The application loads `.env` into its process environment. Values already set in the launching shell take precedence.

## Migrate and start

Stop the application before migrating. From the same PowerShell session, run the one-time migration before starting the PostgreSQL-backed server.

```powershell
.\.venv\Scripts\python.exe migrate_sqlite.py
if ($LASTEXITCODE -ne 0) { throw 'Database migration failed' }
.\start.bat
```

The migration creates the target database if needed, validates the SQLite source and backup, imports all four tables in a transaction, and compares every imported row before commit. It stops if the PostgreSQL destination already contains different data. The original database stays at `database/campus_complaints.db` and its backup is `database/campus_complaints.sqlite-backup.db`. The running application connects to PostgreSQL.

Open [the local application](http://127.0.0.1:8090). To start it without opening a browser, run `.\.venv\Scripts\python.exe server.py`.

## Run the four API tests

With the application running, open a second PowerShell session in the project folder and run:

```powershell
.\.venv\Scripts\python.exe test_apis.py
```

When prompted, enter the application administrator password. Set `CCMS_TEST_ADMIN_EMAIL` if the administrator uses a different email address. Each successful test run registers a test student and creates a resolved test complaint.

## Deploy a demo on Render

1. In the [Render Dashboard](https://dashboard.render.com/), choose **New > Blueprint** and connect the `zain204/university-complaint-system` repository on `main`.
2. Confirm the Blueprint shows a Free Python web service and a Free PostgreSQL database. Enter a unique generated password of at least 16 characters for `CCMS_ADMIN_PASSWORD`, then deploy. The Blueprint connects the service to PostgreSQL through the internal `DATABASE_URL`.
3. After the first deploy, open the service URL and check `/api/health`. In the administrator portal, sign in as `admin@cui.edu.pk` with the password you supplied and verify that **Export Database (.sql)** downloads a file.

Startup creates the four tables, the existing default facility categories, and the demo administrator in the fresh database. The environment variable supplies the password when that administrator is first created. Use synthetic accounts and complaints for demonstrations. Keep the local SQLite migration and backups on your machine.

The Blueprint uses PostgreSQL 15 to match the client available in Render's native runtime for SQL exports. The Free database expires 30 days after creation. [Render native runtimes](https://render.com/docs/native-runtimes) · [Render Free plan limits](https://render.com/docs/free)

## Deploy on Vercel Hobby with Neon Free

Import this repository on `main` into a Vercel Hobby project at the repository root. The Flask entry point in `app.py` serves the existing frontend and API together. In the project's Storage tab, add a Neon database on the Free plan and connect it to the Production environment. Use the pooled `DATABASE_URL` injected by the integration. If the project already has PostgreSQL settings, connect Neon with the `NEON` prefix so its pooled URL is injected as `NEON_DATABASE_URL`. Vercel gives that URL precedence.

Set a unique generated password of at least 16 characters in the Production variable `CCMS_ADMIN_PASSWORD`, then deploy. The first API request creates the four application tables, the standard categories, and the application administrator `admin@cui.edu.pk`. That environment variable supplies the initial password. Vercel stores each session as a token digest in Neon's separate `ccms_private.sessions` table. Hosted sessions expire after 24 hours and signing out revokes the current session across instances.

The Windows app continues to use the existing `PGHOST`, `PGPORT`, `PGUSER`, `PGDATABASE`, and `PGPASSWORD` from the local `.env`. Keep the Neon connection string in Vercel and use synthetic accounts and complaints for the hosted demo.

### Copy demo records from Neon to a separate local database

1. Sign in to the hosted administrator portal and download **Export Database (.sql)**. The file contains the four application tables and their records. Keep it private, as it contains demo account password hashes.
2. From PowerShell in the download directory, create an empty database on your local PostgreSQL 18 server and import the file. Choose a fresh database name if `campus_complaints_demo` already exists. Run with a client that supports PostgreSQL's `COPY FROM STDIN`, such as `psql`.

```powershell
$pgBin = 'C:\Program Files\PostgreSQL\18\bin'
& "$pgBin\createdb.exe" -h localhost -p 5432 -U postgres -W campus_complaints_demo
if ($LASTEXITCODE -ne 0) { throw 'Demo database creation failed. Choose an unused database name.' }
& "$pgBin\psql.exe" -X -h localhost -p 5432 -U postgres -W -d campus_complaints_demo -v ON_ERROR_STOP=1 -f .\campus_complaints_export.sql
if ($LASTEXITCODE -ne 0) { throw 'Demo import failed.' }
```

Open `campus_complaints_demo` in pgAdmin or connect to it with `psql` to browse the imported records. To run the local portal against the demo copy, set `$env:PGDATABASE = 'campus_complaints_demo'` in a dedicated PowerShell session before running `.\start.bat`. Closing that shell restores your normal startup behavior.
