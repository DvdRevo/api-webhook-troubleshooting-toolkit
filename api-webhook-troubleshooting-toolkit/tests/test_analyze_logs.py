import json
import sqlite3
from pathlib import Path

from analyze_logs import load_logs, read_queries

QUERIES = Path(__file__).resolve().parent.parent / "queries.sql"


def write_log(path, entries, extra_lines=()):
    lines = [json.dumps(e) for e in entries] + list(extra_lines)
    path.write_text("\n".join(lines) + "\n")


def entry(i, result, reason, status):
    return {"timestamp": f"2026-01-01T10:0{i}:00+00:00", "request_id": f"r{i}", "event_type": "item.created",
            "event_id": f"e{i}", "status_code": status, "result": result, "reason": reason,
            "duration_ms": float(i), "payload_bytes": 100, "source_ip": "127.0.0.1", "user_agent": "test"}


def test_load_and_summarize(tmp_path):
    log = tmp_path / "webhooks.jsonl"
    write_log(log, [entry(1, "accepted", "accepted", 200),
                    entry(2, "rejected", "invalid_signature", 401),
                    entry(3, "rejected", "invalid_signature", 401)],
              extra_lines=["{not json"])
    conn = sqlite3.connect(":memory:")
    loaded, skipped = load_logs(log, conn)
    assert (loaded, skipped) == (3, 1)

    queries = dict(read_queries(QUERIES))
    total, accepted, rejected, rate = conn.execute(queries["Overall summary"]).fetchone()
    assert (total, accepted, rejected, rate) == (3, 1, 2, 66.7)

    top_reason = conn.execute(queries["Rejections by reason (where to start the root cause analysis)"]).fetchone()
    assert top_reason == ("invalid_signature", 401, 2)


def test_every_query_runs(tmp_path):
    log = tmp_path / "webhooks.jsonl"
    write_log(log, [entry(1, "accepted", "accepted", 200)])
    conn = sqlite3.connect(":memory:")
    load_logs(log, conn)
    for _, sql in read_queries(QUERIES):
        conn.execute(sql).fetchall()
