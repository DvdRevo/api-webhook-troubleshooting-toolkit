"""
Analyze webhook logs with SQL.

Loads logs/webhooks.jsonl (written by webhook_receiver.py) into a SQLite
table called webhook_events, then runs every query in queries.sql and
prints the results.

Usage:
    python analyze_logs.py
    python analyze_logs.py --log logs/webhooks.jsonl --queries queries.sql

The database can also be opened directly for ad-hoc queries:
    sqlite3 logs/webhooks.db
"""

import argparse
import json
import sqlite3
from pathlib import Path

COLUMNS = ["timestamp", "request_id", "event_type", "event_id", "status_code",
           "result", "reason", "duration_ms", "payload_bytes", "source_ip", "user_agent"]


def load_logs(log_file: Path, conn: sqlite3.Connection) -> tuple[int, int]:
    """Load the JSON lines into SQLite. Returns (rows loaded, lines skipped)."""
    conn.execute("DROP TABLE IF EXISTS webhook_events")
    conn.execute("""
        CREATE TABLE webhook_events (
            timestamp     TEXT,
            request_id    TEXT PRIMARY KEY,
            event_type    TEXT,
            event_id      TEXT,
            status_code   INTEGER,
            result        TEXT,
            reason        TEXT,
            duration_ms   REAL,
            payload_bytes INTEGER,
            source_ip     TEXT,
            user_agent    TEXT
        )
    """)
    rows, skipped = [], 0
    with log_file.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                skipped += 1  # a corrupted line should not stop the analysis
                continue
            rows.append(tuple(entry.get(c) for c in COLUMNS))
    conn.executemany(f"INSERT OR IGNORE INTO webhook_events VALUES ({','.join('?' * len(COLUMNS))})", rows)
    conn.commit()
    return len(rows), skipped


def read_queries(queries_file: Path) -> list[tuple[str, str]]:
    """Split queries.sql into (name, sql) pairs using the '-- name:' markers."""
    queries, name, lines = [], None, []
    for line in queries_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("-- name:"):
            if name:
                queries.append((name, "\n".join(lines).strip()))
            name, lines = line.removeprefix("-- name:").strip(), []
        elif name and not line.startswith("--"):
            lines.append(line)
    if name:
        queries.append((name, "\n".join(lines).strip()))
    return queries


def print_table(headers: list[str], rows: list[tuple]) -> None:
    if not rows:
        print("  (no rows)")
        return
    widths = [max(len(str(h)), *(len(str(r[i])) for r in rows)) for i, h in enumerate(headers)]
    print("  " + "  ".join(str(h).ljust(w) for h, w in zip(headers, widths)))
    print("  " + "  ".join("-" * w for w in widths))
    for row in rows:
        print("  " + "  ".join(("-" if v is None else str(v)).ljust(w) for v, w in zip(row, widths)))


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze webhook logs with SQL.")
    parser.add_argument("--log", default="logs/webhooks.jsonl")
    parser.add_argument("--db", default="logs/webhooks.db")
    parser.add_argument("--queries", default="queries.sql")
    args = parser.parse_args()

    log_file = Path(args.log)
    if not log_file.exists():
        print(f"No log file at {log_file}. Run webhook_receiver.py and send_test_webhook.py first.")
        return

    conn = sqlite3.connect(args.db)
    loaded, skipped = load_logs(log_file, conn)
    print(f"Loaded {loaded} log entries into {args.db}" + (f" ({skipped} corrupted lines skipped)" if skipped else ""))

    for name, sql in read_queries(Path(args.queries)):
        cursor = conn.execute(sql)
        print(f"\n== {name} ==")
        print_table([d[0] for d in cursor.description], cursor.fetchall())
    conn.close()


if __name__ == "__main__":
    main()
