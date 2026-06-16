from __future__ import annotations

import json
import os
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from html import escape
from typing import Any
from zoneinfo import ZoneInfo

import firebase_admin
from firebase_admin import firestore
from firebase_functions import https_fn, logger, scheduler_fn
from firebase_functions.params import SecretParam
from openai import OpenAI


OPENAI_API_KEY = SecretParam("OPENAI_API_KEY")
GMAIL_APP_PASSWORD = SecretParam("GMAIL_APP_PASSWORD")

APP_TZ = ZoneInfo("Asia/Kolkata")
DEFAULT_PIN = "934768"
CONFIG_COLLECTION = "learning_mailer"
JOBS_COLLECTION = "jobs"


def _init_app() -> None:
    if not firebase_admin._apps:
        firebase_admin.initialize_app()


def _db() -> firestore.Client:
    _init_app()
    return firestore.client()


DEFAULT_JOBS: dict[str, dict[str, Any]] = {
    "python_interview": {
        "title": "Python Interview Prep",
        "enabled": True,
        "receiverEmail": "sachnaror@gmail.com",
        "senderEmail": "sachnaror@gmail.com",
        "scheduleMode": "daily_at",
        "dailyTime": "03:00",
        "intervalHours": 24,
        "model": "gpt-5.4",
        "topic": "Core Python interview fundamentals",
        "subject": "Python Interview Prep: 10 Questions",
        "prompt": (
            "Create 10 Python interview questions with short answers. For each item include: "
            "question, concise answer, a restaurant analogy, and a short Python restaurant example "
            "when code helps. Keep it practical and beginner-friendly."
        ),
    },
    "ai_concepts": {
        "title": "AI Concepts",
        "enabled": True,
        "receiverEmail": "sachnaror@gmail.com",
        "senderEmail": "sachnaror@gmail.com",
        "scheduleMode": "daily_at",
        "dailyTime": "04:00",
        "intervalHours": 24,
        "model": "gpt-5.4",
        "topic": "AI, LLMs, agents, RAG, embeddings, evaluation, safety, and production AI apps",
        "subject": "AI Concepts: 10 Questions",
        "prompt": (
            "Create 10 AI application learning questions. For each include: short answer, two benefits "
            "in two-line points, two AI app use cases in two-line points, and a small Python restaurant "
            "example only when code is useful. Keep wording easy to understand."
        ),
    },
    "aibe_law": {
        "title": "AIBE Law Exam Prep",
        "enabled": True,
        "receiverEmail": "sachnaror@gmail.com",
        "senderEmail": "sachnaror@gmail.com",
        "scheduleMode": "daily_at",
        "dailyTime": "05:00",
        "intervalHours": 24,
        "model": "gpt-5.4",
        "topic": (
            "AIBE exam preparation across Constitutional Law, CPC, BNSS/CrPC, BNS/IPC, BSA/Evidence, "
            "Family Law, Contract Act, and Professional Ethics"
        ),
        "subject": "AIBE Law Exam Prep: 10 Questions",
        "prompt": (
            "Create 10 AIBE exam-style questions and short answers. Randomly cover these subjects based on "
            "AIBE syllabus and exam patterns: Constitutional Law, CPC, BNSS/CrPC, BNS/IPC, BSA/Evidence, "
            "Family Law, Contract Act, and Professional Ethics. Include a brief memory hook where useful."
        ),
    },
}


def _json_response(payload: dict[str, Any], status: int = 200) -> https_fn.Response:
    return https_fn.Response(
        json.dumps(payload, default=_json_default),
        status=status,
        headers={
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
        },
    )


def _json_default(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _request_json(req: https_fn.Request) -> dict[str, Any]:
    if not req.data:
        return {}
    try:
        parsed = req.get_json(silent=True)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _pin_from_request(req: https_fn.Request) -> str:
    data = _request_json(req)
    return (
        req.args.get("pin")
        or data.get("pin")
        or req.headers.get("X-Dashboard-Pin")
        or ""
    )


def _expected_pin() -> str:
    return os.environ.get("DASHBOARD_PIN", DEFAULT_PIN)


def _require_pin(req: https_fn.Request) -> https_fn.Response | None:
    if _pin_from_request(req) != _expected_pin():
        return _json_response({"ok": False, "error": "Invalid PIN"}, status=401)
    return None


def _jobs_ref():
    return _db().collection(CONFIG_COLLECTION).document("app").collection(JOBS_COLLECTION)


def _get_jobs() -> dict[str, dict[str, Any]]:
    jobs: dict[str, dict[str, Any]] = {}
    for doc in _jobs_ref().stream():
        payload = doc.to_dict() or {}
        jobs[doc.id] = _normalize_job({**DEFAULT_JOBS.get(doc.id, {}), **payload, "id": doc.id})

    if not jobs:
        for job_id, job in DEFAULT_JOBS.items():
            jobs[job_id] = _normalize_job({**job, "id": job_id})
    return jobs


def _save_jobs(jobs: list[dict[str, Any]]) -> None:
    batch = _db().batch()
    for raw_job in jobs:
        job_id = str(raw_job.get("id", "")).strip()
        if job_id not in DEFAULT_JOBS:
            continue
        clean = _clean_job({**DEFAULT_JOBS[job_id], **raw_job})
        batch.set(_jobs_ref().document(job_id), clean, merge=True)
    batch.commit()


def _clean_job(job: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": str(job.get("title", ""))[:120],
        "enabled": bool(job.get("enabled")),
        "receiverEmail": str(job.get("receiverEmail", ""))[:240],
        "senderEmail": str(job.get("senderEmail", ""))[:240],
        "scheduleMode": "interval" if job.get("scheduleMode") == "interval" else "daily_at",
        "dailyTime": _clean_time(str(job.get("dailyTime", "03:00"))),
        "intervalHours": max(1, min(168, int(job.get("intervalHours") or 24))),
        "model": _normalize_model(str(job.get("model", "gpt-5.4")))[:80],
        "topic": str(job.get("topic", ""))[:1000],
        "subject": str(job.get("subject", ""))[:160],
        "prompt": str(job.get("prompt", ""))[:6000],
    }


def _clean_time(value: str) -> str:
    try:
        hour, minute = value.split(":")[:2]
        return f"{max(0, min(23, int(hour))):02d}:{max(0, min(59, int(minute))):02d}"
    except Exception:
        return "03:00"


def _normalize_job(job: dict[str, Any]) -> dict[str, Any]:
    job["model"] = _normalize_model(str(job.get("model", "gpt-5.4")))
    return job


def _normalize_model(model: str) -> str:
    aliases = {
        "gpt-5.4-medium": "gpt-5.4",
    }
    return aliases.get(model.strip(), model.strip() or "gpt-5.4")


def _is_due(job: dict[str, Any], now: datetime) -> bool:
    if not job.get("enabled"):
        return False

    last_sent = _coerce_datetime(job.get("lastSentAt"))
    if job.get("scheduleMode") == "interval":
        if last_sent is None:
            return True
        return now - last_sent.astimezone(APP_TZ) >= timedelta(hours=int(job.get("intervalHours", 24)))

    hour, minute = [int(part) for part in _clean_time(str(job.get("dailyTime", "03:00"))).split(":")]
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if now < target:
        return False
    if last_sent is None:
        return True
    return last_sent.astimezone(APP_TZ).date() < now.date()


def _coerce_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _generate_learning_email(job: dict[str, Any]) -> str:
    api_key = OPENAI_API_KEY.value or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured")

    client = OpenAI(api_key=api_key)
    response = client.responses.create(
        model=_normalize_model(str(job.get("model", "gpt-5.4"))),
        reasoning={"effort": "medium"},
        instructions=(
            "You write concise learning email digests. Return clean HTML only, starting with a heading and "
            "then 10 numbered sections. Use short paragraphs and compact code blocks when code is useful. "
            "Do not include markdown fences."
        ),
        input=(
            f"Digest title: {job.get('title')}\n"
            f"Topic scope: {job.get('topic')}\n"
            f"Required format: {job.get('prompt')}\n"
            "Make every answer short, practical, and easy to remember."
        ),
        max_output_tokens=4500,
    )
    return response.output_text.strip()


def _wrap_email_html(job: dict[str, Any], body_html: str) -> str:
    title = escape(str(job.get("title", "Learning Digest")))
    generated_at = datetime.now(APP_TZ).strftime("%d %b %Y, %I:%M %p IST")
    return f"""<!doctype html>
<html>
  <body style="margin:0;background:#0d1117;color:#e6edf3;font-family:Arial,sans-serif;">
    <div style="max-width:760px;margin:0 auto;padding:28px;">
      <p style="color:#7d8590;margin:0 0 8px;">Generated {generated_at}</p>
      <h1 style="margin:0 0 20px;color:#ffffff;">{title}</h1>
      <div style="line-height:1.6;font-size:15px;">{body_html}</div>
    </div>
  </body>
</html>"""


def _send_email(job: dict[str, Any], body_html: str) -> None:
    password = GMAIL_APP_PASSWORD.value or os.environ.get("GMAIL_APP_PASSWORD")
    sender = str(job.get("senderEmail") or "sachnaror@gmail.com")
    receiver = str(job.get("receiverEmail") or "sachnaror@gmail.com")
    if not password:
        raise RuntimeError("GMAIL_APP_PASSWORD is not configured")

    msg = EmailMessage()
    msg["Subject"] = str(job.get("subject") or job.get("title") or "Learning Digest")
    msg["From"] = sender
    msg["To"] = receiver
    msg.set_content("Your learning digest is ready. Open this email in HTML mode.")
    msg.add_alternative(body_html, subtype="html")

    with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as smtp:
        smtp.starttls()
        smtp.login(sender, password)
        smtp.send_message(msg)


def _run_job(job_id: str, job: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(APP_TZ)
    ref = _jobs_ref().document(job_id)
    ref.set({"lastAttemptAt": now, "lastStatus": "running"}, merge=True)

    content_html = _generate_learning_email(job)
    email_html = _wrap_email_html(job, content_html)
    _send_email(job, email_html)

    result = {
        "lastSentAt": now,
        "lastStatus": "sent",
        "lastError": "",
        "lastSubject": job.get("subject"),
    }
    ref.set(result, merge=True)
    return result


@https_fn.on_request(
    region="asia-south1",
    invoker="public",
    secrets=[OPENAI_API_KEY, GMAIL_APP_PASSWORD],
)
def api(req: https_fn.Request) -> https_fn.Response:
    if req.method == "OPTIONS":
        return _json_response({"ok": True})

    auth_error = _require_pin(req)
    if auth_error:
        return auth_error

    path = req.path.replace("/api", "", 1).strip("/") or "config"
    data = _request_json(req)

    try:
        if req.method == "GET" and path == "config":
            return _json_response({"ok": True, "jobs": list(_get_jobs().values())})

        if req.method == "POST" and path == "config":
            jobs = data.get("jobs")
            if not isinstance(jobs, list):
                return _json_response({"ok": False, "error": "jobs must be a list"}, status=400)
            _save_jobs(jobs)
            return _json_response({"ok": True, "jobs": list(_get_jobs().values())})

        if req.method == "POST" and path == "send-now":
            job_id = str(data.get("jobId", "")).strip()
            jobs = _get_jobs()
            if job_id not in jobs:
                return _json_response({"ok": False, "error": "Unknown job"}, status=404)
            result = _run_job(job_id, jobs[job_id])
            return _json_response({"ok": True, "result": result})

        if req.method == "GET" and path == "health":
            return _json_response({"ok": True, "time": datetime.now(APP_TZ)})

        return _json_response({"ok": False, "error": "Not found"}, status=404)
    except Exception as exc:
        logger.error("API request failed", error=str(exc), path=path)
        return _json_response({"ok": False, "error": str(exc)}, status=500)


@scheduler_fn.on_schedule(
    schedule="every 15 minutes",
    timezone="Asia/Kolkata",
    region="asia-south1",
    secrets=[OPENAI_API_KEY, GMAIL_APP_PASSWORD],
)
def scheduled_learning_digest(event: scheduler_fn.ScheduledEvent) -> None:
    now = datetime.now(APP_TZ)
    for job_id, job in _get_jobs().items():
        if not _is_due(job, now):
            continue
        try:
            _run_job(job_id, job)
            logger.info("Learning email sent", job_id=job_id)
        except Exception as exc:
            _jobs_ref().document(job_id).set(
                {
                    "lastAttemptAt": now,
                    "lastStatus": "failed",
                    "lastError": str(exc)[:1000],
                },
                merge=True,
            )
            logger.error("Learning email failed", job_id=job_id, error=str(exc))
