# Blockchain-Integrated-E-Voting-System-with-Biometric-Face-Authentication

A Django e-voting demo with face capture, OTP validation, and an in-process proof-of-work blockchain.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd evoting
../.venv/bin/python manage.py migrate
../.venv/bin/python manage.py runserver 0.0.0.0:8000
```

Open `http://127.0.0.1:8000/`.

Default admin credentials are `admin` / `admin`. Override them with `EVOTING_ADMIN_USER` and `EVOTING_ADMIN_PASSWORD`.

The development server prints OTP emails to the terminal. For SMTP delivery, set `DJANGO_EMAIL_BACKEND`, `EVOTING_EMAIL_FROM`, and configure Django's SMTP environment variables.
