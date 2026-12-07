# School Management System

A school management system with a React/Vite frontend, an Electron desktop
shell, and a Django REST Framework backend.

## Layout

- `frontend/` — React + Vite web app and Electron desktop shell
- `school_pos/` — Django REST API, admin portal, migrations and management commands

## Configuration

All secrets are supplied through environment files that are **not committed**:

- `school_pos/.env` — `SECRET_KEY`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`,
  `DB_HOST`, `DB_PORT` and related settings
- `frontend/.env` — `VITE_API_URL`

Copy the example files (if present) to `.env`, fill in your own values, and
never commit them. See each folder's README for setup steps.

## Development

```bash
# Backend
cd school_pos
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver 0.0.0.0:8000

# Frontend
cd frontend
npm install
npm run dev
```

## Tests

```bash
cd school_pos && .venv/bin/python manage.py test
cd frontend && npx playwright test
```

The project uses token authentication, explicit CORS allowlists, throttled
login, and campus-scoped queries. See `school_pos/docs/` and
`frontend/docs/` for release, signing and security notes.
