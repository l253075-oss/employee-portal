# GIVE Employee Management System — Web Portal

This is a browser-based, multi-user conversion of the Tkinter desktop employee-management program. It supports:

- Administrator and employee login with password hashes (not plaintext passwords)
- Employee records: create, search, update and delete
- Attendance record management, monthly viewing and employee self-submission for **today only**
- Payroll generation based on attendance; absence deductions are calculated automatically
- Payroll payment marking and CSV export
- In-browser one-time import of the old `employee_database.db` file
- Mobile-responsive layout

## Important security changes from the desktop version

1. Set `ADMIN_PASSWORD` in the deployment environment before the first public launch.
2. Do not use `admin123`, a Card ID, or any short password for a public deployment.
3. The legacy database's plaintext/default employee passwords are **not** imported. In the web portal, open each employee record and set a new password.
4. Use PostgreSQL in production. SQLite is only for local testing.
5. Employee self check-in is not biometric or GPS-verified. For verified attendance, add supervisor approval, QR, geofencing or biometric integration before relying on it for salary decisions.

## Run locally (Windows CMD)

```bat
cd give_employee_web_portal
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
set ADMIN_PASSWORD=Change-this-to-a-long-random-password
set SECRET_KEY=another-long-random-secret
flask --app app run --debug
```

Open `http://127.0.0.1:5000`. Sign in with username `admin` and your configured `ADMIN_PASSWORD`.

## Deploy to Render

1. Create a **private** GitHub repository and upload this folder. Do **not** upload the original `.db` file to GitHub because it holds HR/personal data.
2. In Render, choose **New → Blueprint** and connect the repository. The included `render.yaml` creates a web service and PostgreSQL database.
3. Before deploying, set a strong `ADMIN_PASSWORD` value in the Render dashboard; leave it as a secret, never in code.
4. Deploy. Open the generated `https://...onrender.com` URL, log in as `admin`, then go to **Import DB** and upload the original `employee_database.db` once.
5. Review imported data and configure secure employee passwords before giving staff access.
6. Add a custom domain later if required.

## Deploy to Railway instead

1. Create a Railway project from the GitHub repository.
2. Add a PostgreSQL service.
3. Add environment variables: `DATABASE_URL` (reference the PostgreSQL service), `SECRET_KEY`, `ADMIN_USERNAME=admin`, and a strong `ADMIN_PASSWORD`.
4. Use start command:

```text
gunicorn --workers 2 --bind 0.0.0.0:$PORT app:app
```

## Data privacy / operations checklist

This portal includes CNIC, addresses, contacts and payroll. Before real use, restrict access to authorised staff, use HTTPS (Render/Railway custom deployment domain provides this), take regular encrypted backups, and document who may access/export personal data.
