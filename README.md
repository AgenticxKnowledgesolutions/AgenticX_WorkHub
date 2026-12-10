# AgenticX WorkHub

Internal employee, task and training management system for **AgenticX Knowledge Solutions LLP**.

## Modules

| Module | What it does |
|---|---|
| **People** | Employee records, roles, job titles, departments, working hours; login by an emailed set-password link |
| **Attendance** | Self check-in / check-out with office location check, late / early marking, monthly calendar, holidays |
| **Leave** | Casual Leave, comp-off, half days, Loss of Pay, work-from-home requests and approvals |
| **Daily Work Reports** | One report per working day, missing-report list, review with comments |
| **Tasks** | Assign, acknowledge, start, submit for review, approve / rework, cancel |
| **Meetings** | Schedule, notes, action points, reminders |
| **Documents** | Private company and employee documents with permission-checked downloads |
| **Payroll** | Salary structure, monthly payslips, Loss of Pay, salary advances |
| **LMS & Training** | Courses, internships, workshops, batches, trainers, students, class schedule |
| **Notifications & Audit Log** | In-app alerts and a record of every change |

Roles: Director, Admin, Manager / Team Lead, Trainer, Receptionist, Intern. Each role sees only what it may.

## Project layout

```
backend/     Django + Django REST Framework (API, database, timed jobs, tests)
  apps/      one folder per module
  config/    settings and URLs
  tests/     automated tests
frontend/    React + Vite + Tailwind (built into frontend/dist and served by Django)
```

## Run locally

```bash
pip install -r backend/requirements.txt
npm --prefix frontend install
npm --prefix frontend run build

cd backend
python manage.py migrate
python manage.py createcachetable
python manage.py runserver 127.0.0.1:8000     # open http://127.0.0.1:8000/
python manage.py run_jobs --loop              # second terminal: reminders and daily checks
```

Live reload while developing: `npm --prefix frontend run dev`, then open http://localhost:5173/.

Tests: `cd backend && python manage.py test tests`

## Hosting (summary)

1. Copy `backend/.env.example` to `backend/.env` on the server and fill in `SECRET_KEY`, `DEBUG=False`,
   `ALLOWED_HOSTS`, `SITE_URL`, PostgreSQL details and `FIELD_ENCRYPTION_KEY`.
2. Email settings go in `backend/email.env` (template `backend/email.env.example`).
3. `python manage.py migrate`, `createcachetable`, build the frontend, then run with Gunicorn behind Nginx (https).
4. `python manage.py setup_fresh_start --admin-name "..." --admin-email "..."` creates the first Admin.

Never upload `backend/.env`, `backend/email.env`, the database, `backend/private_files/` or `backend/sent_emails/`.
