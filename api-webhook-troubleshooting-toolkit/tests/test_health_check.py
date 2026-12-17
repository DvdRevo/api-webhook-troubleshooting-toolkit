import requests

from health_check import check_endpoint

REST = {"name": "rest", "type": "rest", "url": "https://example.test"}
GRAPHQL = {"name": "gql", "type": "graphql", "url": "https://example.test/graphql", "query": "{ x }"}


class FakeResponse:
    def __init__(self, status_code, body=None):
        self.status_code = status_code
        self._body = body if body is not None else {}

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class FakeSession:
    """Returns (or raises) the given outcomes in order, one per request."""
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def request(self, *args, **kwargs):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def no_sleep(_):
    pass


def test_ok():
    result = check_endpoint(REST, FakeSession(FakeResponse(200)), no_sleep)
    assert result.status == "OK" and result.attempts == 1


def test_retries_server_error_then_recovers():
    session = FakeSession(FakeResponse(503), FakeResponse(200))
    result = check_endpoint(REST, session, no_sleep)
    assert result.status == "OK" and result.attempts == 2


def test_gives_up_after_three_timeouts():
    session = FakeSession(requests.Timeout(), requests.Timeout(), requests.Timeout())
    result = check_endpoint(REST, session, no_sleep)
    assert result.status == "FAIL" and session.calls == 3
    assert "timeout" in result.reason


def test_client_error_is_not_retried():
    session = FakeSession(FakeResponse(401))
    result = check_endpoint(REST, session, no_sleep)
    assert result.status == "FAIL" and session.calls == 1
    assert "expected 200, got 401" in result.reason


def test_graphql_error_inside_http_200():
    body = {"errors": [{"message": "Cannot query field \"population\" on type \"Country\"."}]}
    result = check_endpoint(GRAPHQL, FakeSession(FakeResponse(200, body)), no_sleep)
    assert result.status == "FAIL"
    assert "population" in result.reason


def test_graphql_ok():
    body = {"data": {"country": {"name": "Guatemala"}}}
    result = check_endpoint(GRAPHQL, FakeSession(FakeResponse(200, body)), no_sleep)
    assert result.status == "OK"
