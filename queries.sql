-- Queries used by analyze_logs.py. Each one starts with "-- name: <title>".
-- Table: webhook_events(timestamp, request_id, event_type, event_id, status_code,
--                       result, reason, duration_ms, payload_bytes, source_ip, user_agent)

-- name: Overall summary
SELECT
    COUNT(*)                                              AS total_requests,
    SUM(result = 'accepted')                              AS accepted,
    SUM(result = 'rejected')                              AS rejected,
    ROUND(100.0 * SUM(result = 'rejected') / COUNT(*), 1) AS rejection_rate_pct
FROM webhook_events;

-- name: Rejections by reason (where to start the root cause analysis)
SELECT reason, status_code, COUNT(*) AS occurrences
FROM webhook_events
WHERE result = 'rejected'
GROUP BY reason, status_code
ORDER BY occurrences DESC;

-- name: Events by type
SELECT
    COALESCE(event_type, '(unknown)') AS event_type,
    COUNT(*)                          AS total,
    SUM(result = 'rejected')          AS rejected
FROM webhook_events
GROUP BY event_type
ORDER BY total DESC;

-- name: Rejections per hour (did something break at a specific time?)
SELECT
    strftime('%Y-%m-%d %H:00', timestamp) AS hour_utc,
    COUNT(*)                              AS rejected
FROM webhook_events
WHERE result = 'rejected'
GROUP BY hour_utc
ORDER BY hour_utc;

-- name: Slowest requests
SELECT timestamp, request_id, event_type, status_code, duration_ms
FROM webhook_events
ORDER BY duration_ms DESC
LIMIT 5;
