def test_create_shortlink(client, fake_redis):
    long_url = "https://example.com/some/long/path"

    res = client.post("/api/v1/links/shorten", json={"longUrl": long_url})

    assert res.status_code == 200
    body = res.json()
    assert len(body["short_id"]) == 7
    assert body["longUrl"] == long_url
    assert body["shortUrl"].endswith(body["short_id"])
    assert "created_at" in body
    assert fake_redis.store[f"link:{body['short_id']}"] == long_url

    # Same URL again returns the same short id
    again = client.post("/api/v1/links/shorten", json={"longUrl": long_url})
    assert again.json()["short_id"] == body["short_id"]
