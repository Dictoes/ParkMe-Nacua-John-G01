# ParkMe

ParkMe is a Django application for managing driver accounts and vehicles, recording parking sessions and locations, saving private photo/note references, setting parking timers, and reviewing parking history and reports.

## Roles

- **Driver** is the default role assigned through public registration.
- **Administrator** is assigned to superusers created with Django's `createsuperuser` command.

Each role has its own protected dashboard. Users can only view and edit their own profile. Drivers can add, edit, and delete vehicles registered to their own account. Vehicle plate numbers are required, normalized, and unique per driver; brand/model and color are optional. Deletion requires confirmation. Django's built-in authentication handles password hashing and session management.

## Requirements

- Python 3.10 or newer
- PostgreSQL 14 or newer (local PostgreSQL or Supabase)
- Python 3.12 is selected for Vercel in `.python-version`

## Local setup

1. Create and activate a virtual environment:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env`. For local development, use a Supabase PostgreSQL connection string from the Supabase dashboard. Generate a private Django `SECRET_KEY` and keep it and the database password in `.env`; `.env` is ignored by Git. Add any deployed HTTPS origin to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`.

4. Apply migrations to Supabase:

   ```bash
   python manage.py migrate
   ```

   Migrations create the account, vehicle, parking, and Django framework tables. Django connects using its trusted server-side database connection; Supabase browser/client API keys are not used.

5. Create the first Administrator account in Supabase:

   ```bash
   python manage.py createsuperuser
   ```

6. Start the development server:

   ```bash
   python manage.py runserver
   ```

Visit `http://127.0.0.1:8000/`. Public registration creates Driver accounts; administrators are created through `createsuperuser`.

The Django application connects server-side to PostgreSQL. Supabase browser/client API keys are not database passwords and must not be put into templates or source code.

## Deploy to Vercel

Vercel detects this Django project from `manage.py`, uses the configured Django application entrypoint, and runs `collectstatic` for the CDN. No custom build command or `vercel.json` is needed for this project.

### 1. Prepare Supabase Storage for uploaded photos

Vercel's filesystem is ephemeral, so uploaded parking photos must use durable object storage. In Supabase:

1. Create a **private** Storage bucket named `parkme-references` (or choose another name).
2. Enable S3 access in Storage settings, create S3 credentials, and copy the endpoint and region shown there.
3. Keep the S3 access key and secret exclusively in Vercel's server-side environment variables. These credentials have broad storage access and must never be exposed to browsers or committed.

The application still serves each photo through its owner-checked Django route; it does not make the bucket public.

### 2. Import the Git repository into Vercel

Import the repository with its root directory set to the project root. Add these variables in **Project Settings → Environment Variables** for Production and Preview as appropriate:

| Variable | Value |
| --- | --- |
| `SECRET_KEY` | A new, private Django secret key |
| `DEBUG` | `False` |
| `ALLOWED_HOSTS` | Comma-separated Vercel deployment hostname and any custom domain, without `https://` |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated origins, including `https://` for each hostname |
| `DB_ENGINE` | `postgresql` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_SSLMODE` | Values from Supabase **Connect → Transaction pooler**; use port `6543` and TLS (`require`) |
| `SUPABASE_STORAGE_BUCKET` | Private bucket name, e.g. `parkme-references` |
| `SUPABASE_STORAGE_ENDPOINT_URL` | S3 endpoint from Supabase Storage settings |
| `SUPABASE_STORAGE_REGION` | Region from Supabase Storage settings |
| `SUPABASE_STORAGE_ACCESS_KEY_ID` | Supabase server-side S3 access key |
| `SUPABASE_STORAGE_SECRET_ACCESS_KEY` | Matching S3 secret |

Vercel deployment hostnames are added automatically from Vercel's system environment variables. Keep `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` explicit for custom domains. Do not use SQLite on Vercel.

### 3. Apply migrations and create an administrator

Apply migrations once from a trusted local machine using the production Supabase database credentials (prefer a direct or session-pooler connection for migration commands):

```powershell
python manage.py migrate
python manage.py createsuperuser
```

Do not run migrations automatically at function startup or on every Vercel build. The current Supabase database may already be migrated; check with `python manage.py showmigrations --plan` before applying changes.

### 4. Verify the deployment

Before deployment, run:

```powershell
python manage.py check
python manage.py check --deploy
python manage.py makemigrations --check --dry-run
python manage.py test
```

`check --deploy` needs the actual production environment (especially `DEBUG=False`, production hosts, and trusted HTTPS origins). Configure HSTS only after HTTPS is confirmed for the domain; `SECURE_HSTS_SECONDS` can be set in Vercel when ready. Vercel terminates HTTPS and ParkMe trusts its forwarded HTTPS protocol when running there.

After deployment, verify the home page, login/registration, admin access, a parking-photo upload, and the protected photo route. Vercel logs are available from the deployment dashboard.

For Vercel's Django runtime, see [Deploy a Django app on Vercel](https://vercel.com/docs/frameworks/full-stack/django). For Supabase serverless database connections and S3 storage, see [Supabase connection methods](https://supabase.com/docs/guides/database/connecting-to-postgres) and [Supabase S3 authentication](https://supabase.com/docs/guides/storage/s3/authentication).

## Tests

Run the full Django test suite with a local or test database configured:

```bash
python manage.py test
```

The tests cover registration and authentication, role-based dashboard access, profile privacy, vehicle CRUD and ownership, parking facilities and locations, sessions, references and photo authorization, timers, search, and reports.

## GitHub preparation

Initialize and publish the project using a repository name that follows the course format, for example `ParkMe-Nacua-JohnBenedict-G01`. Confirm `.env` is not staged before pushing:

```bash
git init
git add .
git status --short
git commit -m "Set up ParkMe account feature"
```

Create a public GitHub repository, add it as `origin`, and push the initial branch. Never commit `.env` or real database credentials.
