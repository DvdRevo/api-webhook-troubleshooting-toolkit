"""
Webhook receiver for troubleshooting practice.

What it does, in the order a real platform would:
  1. Rejects bodies that are too large (413) or not JSON (415 / 400).
  2. Answers a URL-verification "challenge" (many SaaS platforms send one
     when a webhook URL is registered).
  3. Verifies the HMAC-SHA256 signature in the X-Signature header (401).
  4. Checks that the payload says which event it is (422).
  5. Accepts the event (200).

Every request, accepted or rejected, is written as one JSON line to
logs/webhooks.jsonl so it can be analyzed later (see analyze_logs.py).

Run it:
    python webhook_receiver.py            # listens on http://127.0.0.1:5000
"""

import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, request

DEFAULT_SECRET = "dev-secret-change-me"
DEFAULT_LOG_FILE = "logs/webhooks.jsonl"
MAX_BODY_BYTES = 256 * 1024  # 256 KB


def compute_signature(secret: str, body: bytes) -> str:
    """Return the signature a sender should put in the X-Signature header.

    The signature is calculated over the RAW body bytes. If anything changes
    the body (re-serializing JSON, changing spaces or encoding), the
    signature no longer matches. This is a very common root cause of 401s.
    """
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def create_app(secret: str | None = None, log_file: str | None = None) -> Flask:
    """Build the Flask app. Tests call this with their own secret and log file."""
    app = Flask(__name__)
    secret = secret or os.getenv("WEBHOOK_SECRET", DEFAULT_SECRET)
    log_path = Path(log_file or os.getenv("WEBHOOK_LOG_FILE", DEFAULT_LOG_FILE))
    log_path.parent.mkdir(parents=True, exist_ok=True)

    def log_event(entry: dict) -> None:
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.post("/webhook")
    def receive_webhook():
        started = time.perf_counter()
        request_id = str(uuid.uuid4())
        body = request.get_data()  # raw bytes, needed for the signature check
        payload = None

        def respond(status_code: int, reason: str, extra: dict | None = None):
            """Log the request and send the response in one place."""
            event_type = payload.get("event") if isinstance(payload, dict) else None
            event_id = payload.get("id") if isinstance(payload, dict) else None
            log_event({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "request_id": request_id,
                "event_type": event_type,
                "event_id": event_id,
                "status_code": status_code,
                "result": "accepted" if status_code < 400 else "rejected",
                "reason": reason,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                "payload_bytes": len(body),
                "source_ip": request.remote_addr,
                "user_agent": request.headers.get("User-Agent", ""),
            })
            response = {"request_id": request_id, "reason": reason}
            response.update(extra or {})
            return jsonify(response), status_code

        # 1. Size and format checks
        if len(body) > MAX_BODY_BYTES:
            return respond(413, "payload_too_large")
        if not request.is_json:
            return respond(415, "unsupported_content_type")
        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return respond(400, "invalid_json")

        # 2. URL verification challenge: echo it back
        if isinstance(payload, dict) and "challenge" in payload:
            return respond(200, "challenge_answered", {"challenge": payload["challenge"]})

        # 3. Signature check (constant-time compare to avoid timing attacks)
        received = request.headers.get("X-Signature")
        if not received:
            return respond(401, "missing_signature")
        if not hmac.compare_digest(received, compute_signature(secret, body)):
            return respond(401, "invalid_signature")

        # 4. Payload must say what happened
        if not isinstance(payload, dict) or not payload.get("event"):
            return respond(422, "missing_event_type")

        # 5. All good
        return respond(200, "accepted")

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")))
