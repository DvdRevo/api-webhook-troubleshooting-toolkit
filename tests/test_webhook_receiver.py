import json

import pytest

from send_test_webhook import build_request
from webhook_receiver import DEFAULT_SECRET, create_app


@pytest.fixture
def client_and_log(tmp_path):
    log_file = tmp_path / "webhooks.jsonl"
    app = create_app(secret=DEFAULT_SECRET, log_file=str(log_file))
    return app.test_client(), log_file


@pytest.mark.parametrize("scenario, status, reason", [
    ("valid", 200, "accepted"),
    ("bad-signature", 401, "invalid_signature"),
    ("no-signature", 401, "missing_signature"),
    ("reformatted", 401, "invalid_signature"),
    ("invalid-json", 400, "invalid_json"),
    ("wrong-type", 415, "unsupported_content_type"),
    ("missing-event", 422, "missing_event_type"),
    ("challenge", 200, "challenge_answered"),
])
def test_scenarios(client_and_log, scenario, status, reason):
    client, _ = client_and_log
    body, headers = build_request(scenario)
    response = client.post("/webhook", data=body, headers=headers)
    assert response.status_code == status
    assert response.get_json()["reason"] == reason


def test_challenge_is_echoed(client_and_log):
    client, _ = client_and_log
    body, headers = build_request("challenge")
    assert client.post("/webhook", data=body, headers=headers).get_json()["challenge"] == "abc123"


def test_every_request_is_logged(client_and_log):
    client, log_file = client_and_log
    for scenario in ["valid", "bad-signature", "invalid-json"]:
        body, headers = build_request(scenario)
        client.post("/webhook", data=body, headers=headers)
    entries = [json.loads(line) for line in log_file.read_text().splitlines()]
    assert [e["reason"] for e in entries] == ["accepted", "invalid_signature", "invalid_json"]
    assert entries[0]["event_type"] == "item.status_changed"


def test_payload_too_large(client_and_log):
    client, _ = client_and_log
    big = json.dumps({"event": "x", "data": "a" * 300_000})
    response = client.post("/webhook", data=big, headers={"Content-Type": "application/json"})
    assert response.status_code == 413
