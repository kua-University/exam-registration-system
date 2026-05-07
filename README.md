# Exam Registration Prototype

This is a lightweight implementation prototype for Task 6 of the Exam Registration System project.

## Features Implemented
- Login with role-based access (`student`, `officer`, `admin`)
- Exam listing endpoint and UI
- Student registration and cancellation
- Officer/admin exam capacity update
- SQLite persistence
- Transaction-safe seat allocation
- Audit logging

## Demo Credentials
- `student1 / pass123`
- `student2 / pass123`
- `officer1 / pass123`
- `admin1 / pass123`

## Run
From this folder (`prototype`):

```bash
python app.py
```

Open:

```text
http://127.0.0.1:8000
```

## Main API Endpoints
- `POST /api/auth/login`
- `GET /api/exams`
- `POST /api/registrations`
- `GET /api/registrations/my`
- `DELETE /api/registrations/{id}`
- `PATCH /api/exams/{id}/capacity`
- `GET /api/audit?limit=25`

## Notes
- Passwords are plain text in this prototype for speed; production version should use hashed passwords.
- Tokens are in-memory and reset when server restarts.
- Database file is created in your local temp directory by default to avoid OneDrive SQLite lock issues.
- Optional override: set `ERS_DB_PATH` to use a specific SQLite file location.
