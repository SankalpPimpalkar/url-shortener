def test_get_link(client, fake_redis):
    long_url = "https://example.com/some/long/path"
    created = client.post("/api/v1/links/shorten", json={"longUrl": long_url})
    short_id = created.json()["short_id"]

    res = client.get(f"/{short_id}", follow_redirects=False)

    assert res.status_code == 302
    assert res.headers["location"] == long_url


def test_get_link_invalid_format(client):
    res = client.get("/abc", follow_redirects=False)  
    assert res.status_code == 404
