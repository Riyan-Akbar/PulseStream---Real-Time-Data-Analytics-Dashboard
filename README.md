# ⚡ PulseStream – Lightweight Real-Time E-Commerce Analytics Dashboard

A final-year project prototype built with **Python, Streamlit, Faker, Pandas, SQLite and Apache ECharts**.

```
Data Generator  ->  SQLite (pulsestream.db)  ->  Pandas processing  ->  Streamlit dashboard
 (background thread)                              (processor.py)          (app.py + ECharts)
```

## 1. Setup

Requires **Python 3.10 – 3.12**.

```bash
# (recommended) create a virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # macOS / Linux

pip install -r requirements.txt
```

## 2. Run

```bash
streamlit run app.py
```

Open the URL shown in the terminal (normally http://localhost:8501).

**Default admin login (first run only):** `admin` / `Admin@123`
Change it right away from the sidebar → _Change Password_. The password is stored only as a salted PBKDF2 hash.
(You can also set `PULSESTREAM_ADMIN_USER` and `PULSESTREAM_ADMIN_PASSWORD` environment variables before the very first run.)

## 3. Project files

| File                     | Responsibility                                                                           |
| ------------------------ | ---------------------------------------------------------------------------------------- |
| `app.py`                 | Streamlit UI: login, sidebar, 3 tabs, periodic refresh with `st.fragment(run_every=...)` |
| `generator.py`           | Faker-based event generator in a background thread, start/stop, sale burst               |
| `processor.py`           | KPI calculations, time-series filling, tables, formatting (Pandas)                       |
| `database.py`            | SQLite schema, indexes, inserts, SQL aggregations                                        |
| `auth.py`                | Single-admin login, PBKDF2 hashing, change password                                      |
| `config.py`              | All settings, product catalogue, cities                                                  |
| `charts.py`              | Apache ECharts option builders (small helper to keep `app.py` readable)                  |
| `.streamlit/config.toml` | Light theme                                                                              |
| `requirements.txt`       | Pinned, compatible dependencies                                                          |

## 4. How it works

- **Generation vs. refresh are separate.** A single background thread writes small batches to SQLite
  (default: 5 events every 1 s). The dashboard only _reads_. Changing the refresh interval (sidebar) never
  changes how many events are created.
- **Sale burst:** choose intensity (× batch size) and duration, press _Simulate sale burst_. A pulsing banner is
  shown, the activity chart spikes, and generation returns to normal automatically afterwards.
- **Revenue definitions:** Gross = completed purchases · Returned = value of returned purchases ·
  Net = Gross − Returned. Views and add-to-cart events are never counted as sales.
- **Database:** `pulsestream.db` is created automatically, uses WAL mode (reads don't block writes), a UNIQUE
  `event_id`, indexes on date / type / product / city / category, and one transaction per batch.
  Data persists across restarts.
- **Historical tab:** date-range filter, daily revenue/orders, event activity, category trends, product and city
  performance, tables and CSV export. Results are cached for 30 s and read via separate connections, so they do
  not disturb the live view.
- **System Status tab:** every indicator is computed from the real generator state and database (nothing is hard-coded).

## 5. Notes

- All user data (names, emails, genders) is synthetic and produced by Faker.
- Authentication is intentionally simple (one admin, no recovery feature) and is **not** enterprise-grade security.
- If you lose the admin password during local development, you can reset it by deleting the admin row and restarting:
  `python -c "import sqlite3; c=sqlite3.connect('pulsestream.db'); c.execute('DELETE FROM admin_user'); c.commit()"`
  (the default login is then recreated).
- To start with fresh data, stop the app and delete `pulsestream.db` (plus `-wal` / `-shm` files).
- If you edit `generator.py` while the app is running, stop and restart Streamlit so only one generator thread exists.
