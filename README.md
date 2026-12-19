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
