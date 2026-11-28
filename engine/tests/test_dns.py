"""Test resolver reporting and the diagnostic page without live DNS."""

from types import SimpleNamespace

from persona.probe import _grade_dns, check_dns


def _row(cc, kind="dns", asn="AS1"):
    return {"ip": "1.1.1.1", "country": cc, "country_code": cc, "asn": asn, "type": kind}


def test_no_proxy_country_is_baseline_only():
    res = _grade_dns([_row("US"), _row("US")], proxy_country=None)
    assert res["ok"] is True
    assert res["countries"] == ["US"]


def test_matching_country_does_not_verify_route():
    res = _grade_dns([_row("DE"), _row("DE")], proxy_country="DE")
    assert res["ok"] is True
    assert res["isolationVerified"] is None


def test_country_only_service_row_is_used_for_display_and_comparison():
    row = {**_row(" de "), "country_code": None}
    assert _grade_dns([row], proxy_country="DE")["ok"] is True
    res = _grade_dns([row], proxy_country="US")
    assert res["ok"] is False
    assert res["countries"] == ["DE"]
    assert res["isolationVerified"] is None


def test_resolver_outside_proxy_country_is_a_geography_mismatch():
    res = _grade_dns([_row("DE"), _row("US")], proxy_country="DE")
    assert res["ok"] is False
    geography = next(c for c in res["checks"] if "proxy country" in c["name"])
    assert geography["ok"] is False
    assert "US" in geography["detail"]
    assert res["isolationVerified"] is None


def test_missing_country_does_not_count_as_a_match():
    res = _grade_dns([_row("DE"), _row(None)], proxy_country="DE")
    assert not res["ok"]
    assert res["countries"] == ["?", "DE"]


def test_ignores_non_resolver_rows():
    rows = [_row("DE"), {"type": "ip", "country_code": "DE"},
            {"type": "conclusion", "ip": "|"}]
    res = _grade_dns(rows, proxy_country="DE")
    assert len(res["resolvers"]) == 1
    assert res["ok"] is True


def test_no_resolvers_observed_fails_the_first_check():
    res = _grade_dns([{"type": "ip", "country_code": "US"}], proxy_country="US")
    assert res["ok"] is False
    assert res["checks"][0]["ok"] is False


def test_dns_check_uses_same_origin_without_touching_existing_page():
    events = []
    diagnostic = SimpleNamespace(
        goto=lambda url, **_kw: events.append(url),
        evaluate=lambda *_args: {"rows": [_row("DE")]},
        close=lambda: events.append("closed"),
    )
    context = SimpleNamespace(pages=[object()], new_page=lambda: diagnostic)
    res = check_dns(SimpleNamespace(proxy=None), None, context=context)
    assert res["ok"]
    assert events == ["https://bash.ws/", "closed"]


def test_unavailable_dns_check_leaves_isolation_unverified():
    def closed_context():
        raise RuntimeError("context closed")

    res = check_dns(None, None, context=SimpleNamespace(new_page=closed_context))
    assert not res["ok"]
    assert res["isolationVerified"] is None
    assert res["error"] == "context closed"
