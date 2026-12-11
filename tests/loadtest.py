import random
from locust import FastHttpUser, task, between, events, constant_throughput

SHARED_SLUGS = []

@events.test_start.add_listener
def seed_initial_slugs(environment, **kwargs):
    import httpx
    with httpx.Client(base_url=environment.host) as client:
        for i in range(500):
            res = client.post("/api/v1/links/shorten", json={"longUrl": f"https://example.com{i}"})
            if res.status_code in (200, 201):
                data = res.json()
                short_id = data.get("short_id")
                if short_id:
                    SHARED_SLUGS.append(short_id)

class ProductionRatioUser(FastHttpUser):
    # Each user attempts ~10 requests/sec.
    # 100 users = ~1,000 QPS | 500 users = ~5,000 QPS
    wait_time = constant_throughput(10)

    @task(100)  # 100 reads
    def read_redirect(self):
        if not SHARED_SLUGS:
            return
        slug = random.choice(SHARED_SLUGS)
        with self.client.get(
            f"/{slug}", allow_redirects=False, name="/[short_id]", catch_response=True
        ) as res:
            if res.status_code not in (301, 302, 307):
                res.failure(f"Redirect failed: {res.status_code}")

    @task(1)  # 1 write (100:1 read-to-write ratio)
    def write_shorten(self):
        with self.client.post(
            "/api/v1/links/shorten",
            json={"longUrl": f"https://example.com{random.randint(1, 10_000_000)}"},
            catch_response=True,
        ) as res:
            if res.status_code in (200, 201):
                data = res.json()
                short_id = data.get("short_id")
                if short_id and len(SHARED_SLUGS) < 50_000:
                    SHARED_SLUGS.append(short_id)
            else:
                res.failure(f"Create failed: {res.status_code}")

# class ShortenerUser(FastHttpUser):
#     wait_time = between(0.01, 0.05)
#     slugs = []

#     def on_start(self):
#         for i in range(5):
#             with self.client.post(
#                 "/api/v1/links/shorten",
#                 json={"longUrl": f"https://example.com{random.randint(1, 100000)}"},
#                 catch_response=True,
#             ) as res:
#                 if res.status_code in (200, 201):
#                     data = res.json()
#                     short_id = data.get("short_id")
#                     if short_id:
#                         self.slugs.append(short_id)
#                 else:
#                     res.failure(f"Setup failed: {res.status_code}")

#     @task(9)  # 90% of traffic: high-volume redirect reads
#     def test_redirect(self):
#         if not self.slugs:
#             return
#         slug = random.choice(self.slugs)
#         # allow_redirects=False ensures we measure FastAPI, not example.com
#         with self.client.get(
#             f"/{slug}", allow_redirects=False, name="/[slug]", catch_response=True
#         ) as res:
#             if res.status_code not in (301, 302, 307):
#                 res.failure(f"Unexpected redirect status: {res.status_code}")

#     @task(1)  # 10% of traffic: link creation writes
#     def test_create(self):
#         self.client.post(
#             "/api/v1/links/shorten",
#             json={"longUrl": f"https://example.com{random.randint(1, 1000000)}"},
#         )
