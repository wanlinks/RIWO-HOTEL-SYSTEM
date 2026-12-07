# RIWO HOTEL – Room Management System

Flask-based hotel room management app for one hotel location. Includes rooms, guests, bookings, check-in/out, cash and manually verified M-Pesa payments, user roles and reports.

## Deploy on Render (recommended)

1. Extract this ZIP. Create a GitHub repository named `riwo-hotel-system` and upload the **contents** of this folder (so `app.py`, `requirements.txt`, and `render.yaml` are at the repository root).
2. In Render, choose **New + → Blueprint** and connect that GitHub repository. Render reads `render.yaml` and creates the web service plus a 1 GB persistent disk.
3. When prompted, enter strong unique values for `INITIAL_ADMIN_PASSWORD` and `INITIAL_RECEPTION_PASSWORD`. Use at least 12 characters; do not reuse email or banking passwords. Render generates `SECRET_KEY` automatically.
4. Deploy. Open the Render URL and sign in with username `admin` or `reception` and the corresponding password you supplied.
5. Immediately sign in as admin, change the administrator password in Settings, and create/verify staff accounts. Do not share the admin account.

**Important:** The two initial password variables are only used when the database is first created. Changing them later does not reset existing accounts. Use the in-app password settings or recreate accounts if needed.

## Data storage and operational notes

- The SQLite database is stored at `/var/data/hotel.db` on Render's persistent disk. The Blueprint config uses one Gunicorn worker because SQLite is intended here for a single app instance. Do not scale to multiple instances.
- Persistent disks are generally available on paid Render services; check current Render pricing and disk availability before deployment. A disk is not a backup. Export/backup the database regularly and keep a separate copy.
- Use the `/health` endpoint to check service health. HTTPS is provided by Render.
- For a major multi-user operation, multiple app instances, or higher transaction volume, migrate to managed PostgreSQL before scaling.

## Run locally on Windows

1. Install Python 3.10+. Open Command Prompt in this folder.
2. Run `py -m venv .venv`, then `.venv\Scripts\activate`.
3. Run `pip install -r requirements.txt`, then `py app.py`.
4. Open `http://127.0.0.1:5000`. Local starter credentials are `admin / Admin@123` and `reception / Reception@123`; change them immediately.

## M-Pesa status

This version records M-Pesa payments after staff verify the transaction and enter the receipt code. It does **not** initiate STK Push or automatically verify Safaricom callbacks. Daraja integration requires Safaricom developer credentials, a public HTTPS callback and testing. Never put API secrets in source code or send them in chat.

## Scope and checks before live use

This is a deployment-configured starter system, not an audited commercial property-management system. It does not currently include automatic M-Pesa, automated database backups, printed receipts, housekeeping, expenses, password reset, or accounting/tax configuration. Before entering live guest data, test bookings, overlapping dates, payment recording, user permissions, reports and recovery from a backup. Follow applicable privacy and data-protection requirements when handling guest details.
