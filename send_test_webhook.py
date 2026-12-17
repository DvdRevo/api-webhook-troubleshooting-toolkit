"""
Send test webhooks to the receiver to reproduce common problems.

Each scenario recreates a real issue seen in webhook integrations:

    valid           correctly signed event          -> 200 accepted
    bad-signature   signed with the wrong secret     -> 401 invalid_signature
    no-signature    X-Signature header missing       -> 401 missing_signature
    reformatted     body changed after signing       -> 401 invalid_signature
    invalid-json    body is not valid JSON           -> 400 invalid_json
    wrong-type      sent as text/plain               -> 415 unsupported_content_type
    missing-event   signed, but no "event" field     -> 422 missing_event_type
    challenge       URL verification handshake       -> 200 challenge_answered
    all             run every scenario above

Usage:
    python send_test_webhook.py all
    python send_test_webhook.py bad-signature --url http://127.0.0.1:5000/webhook
"""

import argparse
import json
import os
import uuid

import requests

from webhook_receiver import DEFAULT_SECRET, compute_signature

SECRET = os.getenv("WEBHOOK_SECRET", DEFAULT_SECRET)


def sample_event(event: str = "item.status_changed") -> dict:
    return {
        "id": str(uuid.uuid4()),
        "event": event,
        "data": {"item_id": 12345, "column": "status", "from": "Working on it", "to": "Done"},
    }


def build_request(scenario: str) -> tuple[bytes, dict]:
    """Return (body, headers) for a scenario."""
    json_headers = {"Content-Type": "application/json"}

    if scenario == "valid":
        body = json.dumps(sample_event()).encode()
        return body, {**json_headers, "X-Signature": compute_signature(SECRET, body)}

    if scenario == "bad-signature":
        body = json.dumps(sample_event()).encode()
        return body, {**json_headers, "X-Signature": compute_signature("wrong-secret", body)}

    if scenario == "no-signature":
        return json.dumps(sample_event()).encode(), json_headers

    if scenario == "reformatted":
        # Signed compact JSON, but a middleware re-sent it "pretty printed".
        event = sample_event()
        signed_body = json.dumps(event, separators=(",", ":")).encode()
        sent_body = json.dumps(event, indent=2).encode()
        return sent_body, {**json_headers, "X-Signature": compute_signature(SECRET, signed_body)}

    if scenario == "invalid-json":
        body = b'{"event": "item.created", "id": '  # truncated payload
        return body, {**json_headers, "X-Signature": compute_signature(SECRET, body)}

    if scenario == "wrong-type":
        body = json.dumps(sample_event()).encode()
        return body, {"Content-Type": "text/plain", "X-Signature": compute_signature(SECRET, body)}

    if scenario == "missing-event":
        event = sample_event()
        del event["event"]
        body = json.dumps(event).encode()
        return body, {**json_headers, "X-Signature": compute_signature(SECRET, body)}

    if scenario == "challenge":
        return json.dumps({"challenge": "abc123"}).encode(), json_headers

    raise ValueError(f"Unknown scenario: {scenario}")


SCENARIOS = ["valid", "bad-signature", "no-signature", "reformatted",
             "invalid-json", "wrong-type", "missing-event", "challenge"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scenario", choices=SCENARIOS + ["all"])
    parser.add_argument("--url", default="http://127.0.0.1:5000/webhook")
    args = parser.parse_args()

    for scenario in SCENARIOS if args.scenario == "all" else [args.scenario]:
        body, headers = build_request(scenario)
        try:
            r = requests.post(args.url, data=body, headers=headers, timeout=5)
            reason = r.json().get("reason", "") if r.headers.get("Content-Type", "").startswith("application/json") else ""
            print(f"{scenario:<15} -> HTTP {r.status_code}  {reason}")
        except requests.ConnectionError:
            print(f"{scenario:<15} -> could not connect to {args.url}. Is webhook_receiver.py running?")
            break


if __name__ == "__main__":
    main()
