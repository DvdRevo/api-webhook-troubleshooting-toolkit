"""
API health checker for REST and GraphQL endpoints.

For each endpoint in endpoints.json it:
  - sends the request and measures the response time
  - retries timeouts, connection errors and 5xx errors with backoff
  - classifies the result (OK, SLOW or FAIL) with a clear reason
  - for GraphQL, also checks the "errors" field: GraphQL APIs often answer
    HTTP 200 even when the query failed, so the status code alone can lie.

Usage:
    python health_check.py
    python health_check.py --config endpoints.json --report report.json

Exit code is 1 if any endpoint fails, so it can run in a cron job or CI.
"""

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass

import requests

SLOW_THRESHOLD_MS = 1500
MAX_ATTEMPTS = 3


@dataclass
class CheckResult:
    name: str
    status: str            # OK, SLOW or FAIL
    http_status: int | None
    latency_ms: float | None
    attempts: int
    reason: str


def _send(session, endpoint: dict):
    """Send one request for an endpoint (REST or GraphQL)."""
    timeout = endpoint.get("timeout", 5)
    if endpoint["type"] == "graphql":
        return session.request(
            "POST", endpoint["url"], timeout=timeout,
            json={"query": endpoint["query"], "variables": endpoint.get("variables", {})},
        )
    return session.request(endpoint.get("method", "GET"), endpoint["url"], timeout=timeout)


def check_endpoint(endpoint: dict, session=None, sleep=time.sleep) -> CheckResult:
    """Check one endpoint, retrying problems that are usually temporary."""
    session = session or requests.Session()
    expected = endpoint.get("expected_status", 200)
    reason = "unknown error"
    http_status = None
    latency_ms = None

    for attempt in range(1, MAX_ATTEMPTS + 1):
        started = time.perf_counter()
        try:
            response = _send(session, endpoint)
        except requests.Timeout:
            reason = f"timeout after {endpoint.get('timeout', 5)}s"
        except requests.ConnectionError as exc:
            reason = f"connection error (DNS, network or SSL): {type(exc).__name__}"
        else:
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            http_status = response.status_code

            if 500 <= http_status < 600:
                reason = f"server error {http_status}"          # retry these
            elif http_status != expected:
                # 4xx errors are usually our fault (auth, URL, bad query): don't retry
                detail = _graphql_error(response) if endpoint["type"] == "graphql" else None
                reason = f"expected {expected}, got {http_status}" + (f": {detail}" if detail else "")
                return CheckResult(endpoint["name"], "FAIL", http_status, latency_ms, attempt, reason)
            else:
                if endpoint["type"] == "graphql":
                    detail = _graphql_error(response)
                    if detail:
                        return CheckResult(endpoint["name"], "FAIL", http_status, latency_ms, attempt,
                                           f"GraphQL error with HTTP {http_status}: {detail}")
                status = "SLOW" if latency_ms > endpoint.get("slow_ms", SLOW_THRESHOLD_MS) else "OK"
                return CheckResult(endpoint["name"], status, http_status, latency_ms, attempt,
                                   "responded" if status == "OK" else f"slower than {endpoint.get('slow_ms', SLOW_THRESHOLD_MS)} ms")

        if attempt < MAX_ATTEMPTS:
            sleep(2 ** (attempt - 1))  # 1s, 2s: exponential backoff

    return CheckResult(endpoint["name"], "FAIL", http_status, latency_ms, MAX_ATTEMPTS,
                       f"{reason} (after {MAX_ATTEMPTS} attempts)")


def _graphql_error(response) -> str | None:
    """Return the first GraphQL error message, if the body has one."""
    try:
        body = response.json()
    except ValueError:
        return "response is not valid JSON"
    errors = body.get("errors") if isinstance(body, dict) else None
    if errors:
        return errors[0].get("message", str(errors[0]))
    return None


def print_report(results: list[CheckResult]) -> None:
    print(f"{'ENDPOINT':<38} {'STATUS':<6} {'HTTP':<5} {'MS':>8} {'TRIES':>5}  REASON")
    print("-" * 100)
    for r in results:
        http = str(r.http_status) if r.http_status else "-"
        ms = f"{r.latency_ms:.0f}" if r.latency_ms is not None else "-"
        print(f"{r.name:<38} {r.status:<6} {http:<5} {ms:>8} {r.attempts:>5}  {r.reason}")
    failed = sum(r.status == "FAIL" for r in results)
    print(f"\n{len(results) - failed}/{len(results)} endpoints healthy")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check REST and GraphQL endpoints.")
    parser.add_argument("--config", default="endpoints.json")
    parser.add_argument("--report", help="also save results to this JSON file")
    args = parser.parse_args()

    with open(args.config, encoding="utf-8") as f:
        endpoints = json.load(f)

    session = requests.Session()
    session.headers["User-Agent"] = "api-webhook-troubleshooting-toolkit/1.0"
    results = [check_endpoint(e, session) for e in endpoints]
    print_report(results)

    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump([asdict(r) for r in results], f, indent=2)
        print(f"Report saved to {args.report}")

    return 1 if any(r.status == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
