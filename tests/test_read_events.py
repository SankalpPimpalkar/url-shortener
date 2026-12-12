from src.analytics.schemas import AnalyticsPoint, AnalyticsResponse, Granularity


def test_read_events(client, monkeypatch):
    calls = {}

    # SQLite has no time_bucket()/INTERVAL, so the TimescaleDB query cannot run
    # in these tests. Stub the service and test the route layer only.
    async def fake_read_events(short_id, duration, session, start=None, end=None):
        calls.update(short_id=short_id, duration=duration)
        return AnalyticsResponse(
            short_id=short_id,
            granularity=duration,
            start=start,
            end=end,
            total=2,
            data=[
                AnalyticsPoint(bucket="2026-12-12T00:00:00Z", os="Windows", count=2)
            ],
        )

    monkeypatch.setattr("src.analytics.routing.read_events", fake_read_events)

    res = client.get("/api/v1/analytics/abcdefg?duration=month")

    assert res.status_code == 200
    body = res.json()
    assert calls == {"short_id": "abcdefg", "duration": Granularity.MONTH}
    assert body["short_id"] == "abcdefg"
    assert body["granularity"] == "month"
    assert body["total"] == 2
    assert body["data"][0]["os"] == "Windows"
    assert body["data"][0]["count"] == 2
