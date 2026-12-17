# API & Webhook Troubleshooting Toolkit

A small Python toolkit for practicing the work a SaaS technical support engineer does every day: receiving and validating webhooks, checking REST and GraphQL APIs, and finding the root cause of failures in logs with SQL.

> Personal learning project. It uses free public APIs and made-up sample events only: no company code or data.

| Tool | What it does | Skills |
|---|---|---|
| `webhook_receiver.py` | Flask endpoint that receives webhooks, verifies HMAC-SHA256 signatures, answers URL-verification challenges and logs every request | Webhooks, HTTP status codes, security |
| `send_test_webhook.py` | Sends 8 test scenarios that reproduce common integration problems | Reproducing issues |
| `health_check.py` | Checks REST and GraphQL endpoints with timeouts, retries and backoff, and explains each failure | REST, GraphQL, error handling |
| `analyze_logs.py` + `queries.sql` | Loads the webhook logs into SQLite and runs SQL queries to find patterns | SQL, root cause analysis |

## Quick start

Requires Python 3.10 or newer.

```bash
git clone https://github.com/DvdRevo/api-webhook-troubleshooting-toolkit.git
cd api-webhook-troubleshooting-toolkit
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 1. Receive webhooks

```bash
python webhook_receiver.py
```

It listens on `http://127.0.0.1:5000/webhook`. The signing secret comes from the `WEBHOOK_SECRET` environment variable (default: `dev-secret-change-me`).

### 2. Send test scenarios

In a second terminal:

```bash
python send_test_webhook.py all
```

```
valid           -> HTTP 200  accepted
bad-signature   -> HTTP 401  invalid_signature
no-signature    -> HTTP 401  missing_signature
reformatted     -> HTTP 401  invalid_signature
invalid-json    -> HTTP 400  invalid_json
wrong-type      -> HTTP 415  unsupported_content_type
missing-event   -> HTTP 422  missing_event_type
challenge       -> HTTP 200  challenge_answered
```

The same requests can be sent from Postman. The signature is `sha256=` followed by the HMAC-SHA256 of the raw body, in the `X-Signature` header.

### 3. Find the root cause with SQL

```bash
python analyze_logs.py
```

```
== Overall summary ==
  total_requests  accepted  rejected  rejection_rate_pct
  10              3         7         70.0

== Rejections by reason (where to start the root cause analysis) ==
  reason                    status_code  occurrences
  invalid_signature         401          3
  invalid_json              400          1
  ...
```

The database is saved to `logs/webhooks.db`, so additional queries can be run directly: `sqlite3 logs/webhooks.db`.

### 4. Check API health

```bash
python health_check.py --report report.json
```

Endpoints are configured in `endpoints.json`. Three of them fail on purpose to show how each problem is reported. Example output (response times and exact error messages will vary):

```
ENDPOINT                               STATUS HTTP     MS TRIES  REASON
GitHub REST API                        OK     200     191     1  responded
Countries GraphQL - Guatemala          OK     200     240     1  responded
Countries GraphQL - broken (demo)      FAIL   400     210     1  expected 200, got 400: Cannot query field "population" on type "Country".
httpbin - server error 500 (demo)      FAIL   500     180     3  server error 500 (after 3 attempts)
httpbin - slow response (demo)         FAIL   -         -     3  timeout after 3s (after 3 attempts)
```

The exit code is `1` when any endpoint fails, so the checker can run in a cron job or a CI pipeline.

## Troubleshooting scenarios

Each common problem, how the toolkit surfaces it, and the usual fix:

| Symptom | How to confirm | Likely root cause | Fix |
|---|---|---|---|
| Webhooks rejected with **401 invalid_signature** | `analyze_logs.py` shows `invalid_signature`; reproduce with `send_test_webhook.py bad-signature` | Sender and receiver use different secrets | Rotate or re-share the secret; confirm both sides use the same one |
| **401 invalid_signature** even though the secret is right | Reproduce with `send_test_webhook.py reformatted` | The body was changed after signing (a proxy or middleware re-formatted the JSON) | Verify the signature against the **raw** body bytes, before any parsing |
| **401 missing_signature** | Check request headers in Postman | Signature header not configured, or stripped by a proxy | Configure the header; check the proxy's header rules |
| **400 invalid_json** | Log shows the payload size; the body is truncated | Sender cut the payload off, or the connection dropped | Check the sender's payload limits and retry logic |
| **415 unsupported_content_type** | Compare the `Content-Type` header | Sent as `text/plain` or form data | Send `Content-Type: application/json` |
| **422 missing_event_type** | Signature is valid, but the payload lacks `event` | Sender changed its payload format (version change) | Compare with the documented schema; update the parser |
| Webhook URL "won't verify" when registering it | `send_test_webhook.py challenge` | Endpoint doesn't echo the `challenge` value | Return the challenge in the response body |
| GraphQL call "works" but data is missing | `health_check.py` reports a GraphQL error | GraphQL can return errors inside an HTTP 200 response | Always check the `errors` field, not just the status code |
| Intermittent **5xx** or timeouts | Checker shows several attempts before failing | Upstream outage or overload | Retry with backoff; escalate to the provider with request IDs and timestamps |
| **4xx** from an API | Checker fails on the first attempt (no retries) | Our side: auth, URL or query | Fix the request; retrying won't help |

## Run the tests

```bash
pip install -r requirements-dev.txt
pytest
```

19 tests cover every webhook scenario, the retry rules, GraphQL error detection and the SQL queries. They don't need internet access.

## Project structure

```
├── webhook_receiver.py     # Flask webhook endpoint
├── send_test_webhook.py    # test scenarios
├── health_check.py         # REST + GraphQL checker
├── endpoints.json          # endpoints to check
├── analyze_logs.py         # loads logs into SQLite and runs queries
├── queries.sql             # the SQL used for the analysis
└── tests/                  # pytest suite
```

## Author

David Revolorio, Technical Support Engineer. [LinkedIn](https://www.linkedin.com/in/david-revolorio-31a048259/)
