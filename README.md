# Firebase Learning Mailer

Python Cloud Functions + Firebase Hosting app that emails three editable learning digests:

- Python Concepts Revision at 3:00 AM IST
- AI Concepts at 4:00 AM IST


The dashboard is protected by the PIN `4987539` by default and lets you edit receiver email, sender Gmail, schedule mode, daily time, interval, model, topic, prompt, enable/disable, and send-now.

The default model field is set to `gpt-5.4` with medium reasoning effort in the backend. If OpenAI returns an unknown-model error during the first send, change the model field in the dashboard to the exact API model ID available on your account.

## What You Need

- A second Firebase project on the Blaze plan
- Firebase CLI logged in as `sachnaror@gmail.com`
- OpenAI API key
- Gmail App Password for the sender Gmail account

Gmail SMTP normally requires a Google App Password, not your regular Gmail password.

## Setup

From this folder:

```bash
cd /Users/homesachin/Desktop/zoneone/firebase-learning-mailer
cp .firebaserc.example .firebaserc
```

Edit `.firebaserc` and replace `your-second-firebase-project-id` with the Firebase project ID.

Install Firebase CLI if needed:

```bash
npm install -g firebase-tools
firebase login
```

Enable Firestore in the Firebase console for the new project.

Install Python dependencies into the root `.venv`, then expose it to Firebase as `functions/venv`:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r functions/requirements.txt
ln -s ../.venv functions/venv
```

Firebase's Python emulator expects a folder named `venv` inside the configured functions source folder. This project keeps the actual virtualenv at the app root and uses `functions/venv` as a local pointer to it.

Set secrets:

```bash
firebase functions:secrets:set OPENAI_API_KEY
firebase functions:secrets:set GMAIL_APP_PASSWORD
```

Deploy:

```bash
firebase deploy
```

Firebase Hosting will print a random project URL like:

```text
https://your-project-id.web.app
```

Open that URL and enter PIN `4987539`.

## Optional PIN Change

The default PIN is in `functions/main.py` as `4987539`. To override it without editing code, set an environment variable named `DASHBOARD_PIN` for the deployed function runtime.

## Local Notes

The frontend is plain HTML/CSS/JS in `public/`. The backend is one Python HTTP function named `api` plus one scheduled function named `scheduled_learning_digest`.

The scheduled function runs every 15 minutes and checks Firestore for editable times. This is intentional: changing exact Cloud Scheduler cron jobs from the dashboard would require redeploying or granting extra Google Cloud permissions, while this design lets the dashboard timing changes take effect through Firestore.

## Sources Checked

- Firebase docs confirm Python Cloud Functions support and Firebase CLI deployment setup.
- Firebase scheduled functions support `scheduler_fn.on_schedule` with cron/App Engine schedules.
- Firebase secret parameters can bind Secret Manager values to Python functions.
- OpenAI Responses API supports creating model responses from Python.
