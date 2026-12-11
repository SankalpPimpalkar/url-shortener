# URL Shortener

A URL shortening service built with FastAPI, PostgreSQL, Redis and TimescaleDB. It converts long URLs into 7 character Base62 short IDs derived from a salted SHA-256 hash, redirects short URLs with HTTP 302, caches lookups in Redis, and records click events through a Redis Stream consumed by a separate worker that writes to a TimescaleDB hypertable. Core ideas: deterministic ID generation with salt-based collision retries, a read-through cache, and asynchronous event ingestion so redirects are not blocked by analytics writes. Analytics is still in development.

**Load test summary** (Locust, 5 min, single-node Docker Compose, details in [Load Test Results](#load-test-results)):

| Metric | Result |
|--------|--------|
| Total requests | 440,987 with 0 failures |
| Sustained throughput | 1,469.96 req/s (99:1 read to write) |
| Redirect latency (`GET /[short_id]`) | p50 9 ms, p95 32 ms, p99 67 ms |
| Create latency (`POST /api/v1/links/shorten`) | p50 13 ms, p95 36 ms, p99 72 ms |
| Click pipeline | 1,434.35 events/s ingested, 6 pending, 99.997% drain efficiency |

## Table of Contents

- [Project Overview](#project-overview)
- [Key Features](#key-features)
- [Core Components](#core-components)
  - [1. ID Generation (`src/core/hashing.py`)](#1-id-generation-srccorehashingpy)
  - [2. Link Service (`src/links/service.py`)](#2-link-service-srclinksservicepy)
  - [3. Link Routes (`src/links/routing.py`)](#3-link-routes-srclinksroutingpy)
  - [4. App and Redirect Route (`src/main.py`)](#4-app-and-redirect-route-srcmainpy)
  - [5. Database and Cache (`src/database.py`)](#5-database-and-cache-srcdatabasepy)
  - [6. Click Event Producer (`src/analytics/service.py`)](#6-click-event-producer-srcanalyticsservicepy)
  - [7. Click Event Model (`src/analytics/models.py`)](#7-click-event-model-srcanalyticsmodelspy)
  - [8. Analytics Worker (`src/analytics/worker.py`)](#8-analytics-worker-srcanalyticsworkerpy)
  - [9. Configuration (`src/config.py`)](#9-configuration-srcconfigpy)
- [Project Structure](#project-structure)
- [Installation & Setup](#installation--setup)
  - [Prerequisites](#prerequisites)
  - [Clone and Configure](#clone-and-configure)
  - [Run with Docker Compose](#run-with-docker-compose)
  - [Run Locally with uv](#run-locally-with-uv)
- [Usage Examples](#usage-examples)
  - [Create a Short URL](#create-a-short-url)
  - [Follow a Short URL](#follow-a-short-url)
  - [Generate an ID in Python](#generate-an-id-in-python)
- [How It Works](#how-it-works)
- [Load Test Results](#load-test-results)
  - [Capacity Targets](#capacity-targets)
  - [Test Setup](#test-setup)
  - [HTTP Performance](#http-performance)
  - [Async Pipeline Health](#async-pipeline-health)
  - [Horizontal Scaling Projection](#horizontal-scaling-projection)
  - [Resource Footprint](#resource-footprint)
- [Project Roadmap & Commit History](#project-roadmap--commit-history)
  - [Commit History](#commit-history)
  - [Roadmap](#roadmap)

## Project Overview

Short links must be cheap to create, fast to resolve, and must not collide. Click tracking adds write load that should not slow down the redirect path. This project handles resolution with a cache in front of PostgreSQL, and handles click tracking by pushing events to a Redis Stream and persisting them out of band.

1. **Base62 short IDs**: 7 characters from `0-9a-zA-Z`, giving $62^7 \approx 3.5 \times 10^{12}$ possible IDs.
2. **Salted hashing**: the ID is `SHA-256(longUrl + salt)` reduced modulo $62^7$ and Base62 encoded; a different salt is tried on collision.
3. **Idempotent creation**: the same long URL maps to the same short ID.
4. **Read-through cache**: Redis stores `link:<short_id>` to long URL mappings with a TTL.
5. **302 redirects**: every click reaches the server so it can be recorded.
6. **Queued analytics**: click events go to a Redis Stream, and a worker batch-inserts them into TimescaleDB.
7. **Time-chunked event storage**: the `events` hypertable uses 1 day chunks and drops data older than 3 months.

## Key Features

- **Short URL creation**: `POST /api/v1/links/shorten`
  - Validates input as `HttpUrl` and rejects URLs longer than 2048 characters
  - Returns the same short ID for a repeated long URL
  - Retries with a new salt (up to `MAX_URL_GENERATION_ATTEMPTS`, default 3) on collision
- **Redirection**: `GET /{short_id}`
  - Validates the ID against `^[0-9a-zA-Z]{7,8}$`
  - Responds with 302 Found
- **Redis caching**
  - Cache writes on create and on read
  - Redis failures are swallowed so the app falls back to the database
- **Click analytics pipeline**
  - Captures IP, user agent, referer and accept-language
  - Redis Stream `clicks` with approximate max length `REDIS_QUEUE_SIZE`
  - Consumer group with acknowledgement and reclaiming of stale entries
  - TimescaleDB hypertable with chunking and retention policy
- **Containerized stack**: app, worker, TimescaleDB, Redis and RedisInsight via Docker Compose

## Core Components

### 1. ID Generation (`src/core/hashing.py`)

| Name                                       | Implementation                                           | Behavior                                                 |
| ------------------------------------------ | -------------------------------------------------------- | -------------------------------------------------------- |
| `ALPHABET`                               | `string.digits + string.ascii_letters`                 | 62 character set                                         |
| `encode_base62(n, length=7)`             | repeated `divmod(n, 62)`                               | Fixed-length Base62 string, most significant digit first |
| `generate_id(longUrl, salt=0, length=7)` | SHA-256 of `f"{longUrl}{salt}"` modulo $62^{length}$ | Deterministic ID per URL and salt                        |

```python
def generate_id(longUrl, salt=0, length=7):
    digest = hashlib.sha256(f"{longUrl}{salt}".encode()).digest()
    n = int.from_bytes(digest, "big") % (62**length)
    return encode_base62(n, length)
```

### 2. Link Service (`src/links/service.py`)

`create_link(longUrl, session)` loops over salts, looks up the candidate ID, returns an existing row if the long URL matches, moves to the next salt on a mismatch, and otherwise inserts inside a nested transaction. An `IntegrityError` from a concurrent insert is handled by re-reading the row. It raises `RuntimeError` when all attempts fail. `get_link` reads from Redis first and falls back to the database.

```python
for salt in range(CONFIG.MAX_URL_GENERATION_ATTEMPTS):
    short_id = generate_id(longUrl, salt)
    existing = get_row(short_id)
    if existing:
        if existing.longUrl == longUrl:
            return existing
        continue
    link = Link(short_id=short_id, longUrl=longUrl)
    try:
        with session.begin_nested():
            session.add(link)
            session.flush()
    except IntegrityError:
        ...
```

The `Link` model (`src/links/models.py`) has `short_id` (primary key, max 8), `longUrl` (max 2048) and `created_at` (UTC). Request and response schemas `LinkCreate` and `LinkResponse` are in `src/links/schemas.py`.

### 3. Link Routes (`src/links/routing.py`)

| Name                           | Implementation      | Behavior                                                                               |
| ------------------------------ | ------------------- | -------------------------------------------------------------------------------------- |
| `POST /api/v1/links/shorten` | `create_shorturl` | Calls `create_link`, caches the mapping with `cache_set`, returns `LinkResponse` |

```python
@router.post("/shorten", response_model=LinkResponse)
async def create_shorturl(
    payload: LinkCreate, session: SessionDep, req: Request, redis: RedisDep
):
```

### 4. App and Redirect Route (`src/main.py`)

Creates the `FastAPI` app with a lifespan that runs `init_db()` and `init_redis(app)`, and closes Redis on shutdown. Mounts the link router under `/api/v1/links` and defines the redirect route. The click event is enqueued as a background task so it runs after the response is prepared.

| Name                | Implementation | Behavior                                                           |
| ------------------- | -------------- | ------------------------------------------------------------------ |
| `GET /{short_id}` | `redirect`   | 404 on invalid format or unknown ID, otherwise 302 to the long URL |

```python
longUrl = await get_link(short_id, session, redis)
bg.add_task(create_event, short_id, redis, req)
if not longUrl:
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid link")
return RedirectResponse(url=longUrl, status_code=status.HTTP_302_FOUND)
```

### 5. Database and Cache (`src/database.py`)

| Name                             | Implementation                                             | Behavior                                              |
| -------------------------------- | ---------------------------------------------------------- | ----------------------------------------------------- |
| `engine`                       | `create_engine(CONFIG.POSTGRES_URL, pool_pre_ping=True)` | Shared SQLAlchemy engine                              |
| `init_db`                      | `SQLModel.metadata.create_all`                           | Creates tables at startup                             |
| `get_session` / `SessionDep` | FastAPI dependency                                         | Session per request                                   |
| `init_redis` / `close_redis` | `redis.asyncio.from_url`                                 | Pool of 50 connections, 2 s timeouts, ping on startup |
| `cache_get`                    | `redis.get`                                              | Returns `None` on `RedisError`                    |
| `cache_set`                    | `redis.set(key, value, ex=ttl)`                          | Default `ttl=3600` seconds, ignores `RedisError`  |

```python
async def cache_set(redis: Redis, key: str, value: str, ttl: int = 3600):
    try:
        await redis.set(key, value, ex=ttl)
    except RedisError:
        pass
```

### 6. Click Event Producer (`src/analytics/service.py`)

`create_event(short_id, redis, req)` builds a dict with `short_id`, `ts`, `ip`, `ua`, `ref`, `lang` and appends it to the `clicks` stream with `XADD`. Errors are ignored so analytics cannot break a redirect.

```python
await redis.xadd(
    "clicks",
    {"data": json.dumps(event)},
    maxlen=CONFIG.REDIS_QUEUE_SIZE,
    approximate=True,
)
```

### 7. Click Event Model (`src/analytics/models.py`)

`Event` is a `TimescaleModel` mapped to the `events` table with composite primary key (`ts`, `stream_id`) and an index on `short_id`.

| Setting                     | Value                 |
| --------------------------- | --------------------- |
| `__time_column__`         | `ts`                |
| `__chunk_time_interval__` | `INTERVAL 1 day`    |
| `__drop_after__`          | `INTERVAL 3 months` |

### 8. Analytics Worker (`src/analytics/worker.py`)

Runs as `python -m src.analytics.worker`. Creates the consumer group `click_writers` on stream `clicks`, then loops: reclaim entries idle for 60 s with `XAUTOCLAIM`, read up to 500 new entries with `XREADGROUP` (5 s block), insert rows with `ON CONFLICT DO NOTHING`, then `XACK`. On a DB error the entries are not acknowledged and are retried. Malformed payloads are skipped and acknowledged.

| Function   | Behavior                                         |
| ---------- | ------------------------------------------------ |
| `to_row` | Converts a stream entry to an `Event` row dict |
| `write`  | Bulk insert in a session                         |
| `handle` | Parse, write in a thread, ack                    |
| `main`   | Group setup and consume loop                     |

```python
s.execute(insert(Event).values(rows).on_conflict_do_nothing())
```

### 9. Configuration (`src/config.py`)

`Settings` (pydantic-settings) exposes the module-level `CONFIG`.

| Variable                                                                     | Default     | Purpose                       |
| ---------------------------------------------------------------------------- | ----------- | ----------------------------- |
| `APP_PORT`                                                                 | `8000`    | App port                      |
| `MAX_URL_GENERATION_ATTEMPTS`                                              | `3`       | Salt retries                  |
| `REDIS_QUEUE_SIZE`                                                         | `1000000` | Approximate stream max length |
| `POSTGRES_URL`                                                             | required    | SQLAlchemy URL                |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | required    | Database settings             |
| `REDIS_PASSWORD`, `REDIS_URL`                                            | required    | Redis settings                |

## Project Structure

```text
url-shortener/
├── .dockerignore          # Docker build exclusions
├── .gitignore             # Git exclusions
├── .python-version        # Python 3.13
├── Dockerfile             # Python 3.13 image, installs deps with uv
├── docker-compose.yml     # app, worker, TimescaleDB, Redis, RedisInsight
├── pyproject.toml         # Project metadata and dependencies
├── uv.lock                # Locked dependencies
├── README.md              # This file
└── src/
    ├── main.py            # FastAPI app, lifespan, redirect route
    ├── config.py          # Settings from environment
    ├── database.py        # Postgres engine, Redis client, cache helpers
    ├── core/
    │   └── hashing.py     # Base62 encoding and ID generation
    ├── links/
    │   ├── models.py      # Link table
    │   ├── schemas.py     # Request/response models
    │   ├── routing.py     # POST /shorten
    │   └── service.py     # create_link, get_link
    └── analytics/
        ├── models.py      # Event hypertable model
        ├── service.py     # Enqueue click events
        └── worker.py      # Stream consumer writing to TimescaleDB
```

## Installation & Setup

### Prerequisites

- Python 3.13 or newer
- [uv](https://docs.astral.sh/uv/)
- Docker and Docker Compose (for the full stack)

```bash
# macOS
brew install uv
# Linux / macOS (alternative)
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Clone and Configure

```bash
git clone https://github.com/SankalpPimpalkar/url-shortener
cd url-shortener
```

Create a `.env` file in the project root. Variables read by `src/config.py` and `docker-compose.yml`:

```bash
POSTGRES_USER=<user>
POSTGRES_PASSWORD=<password>
POSTGRES_DB=<database>
POSTGRES_PORT=5432
POSTGRES_URL=postgresql+psycopg://<user>:<password>@localhost:5432/<database>
REDIS_PASSWORD=<password>
REDIS_URL=redis://:<password>@localhost:6379/0
```

### Run with Docker Compose

Compose overrides `POSTGRES_URL` and `REDIS_URL` for the containers.

```bash
docker compose up --build
```

### Run Locally with uv

Start only the data stores, then run the app and worker on the host.

```bash
uv sync
docker compose up -d db_service redis
uv run fastapi dev src/main.py
uv run python -m src.analytics.worker
```

## Usage Examples

### Create a Short URL

```bash
curl -X POST http://localhost:8000/api/v1/links/shorten \
  -H "Content-Type: application/json" \
  -d '{"longUrl": "https://example.com/some/long/path"}'
```

The response contains `short_id`, `shortUrl`, `longUrl` and `created_at`.

### Follow a Short URL

```bash
curl -i http://localhost:8000/<short_id>
```

Expected: `302 Found` with a `location` header. A click event is added to the `clicks` stream.

### Generate an ID in Python

```python
from src.core.hashing import generate_id

print(generate_id("https://example.com", salt=0))
print(generate_id("https://example.com", salt=1))
```

## How It Works

1. **Generate a candidate ID** from the URL and a salt.

   ```python
   short_id = generate_id(longUrl, salt)
   ```
2. **Resolve collisions.** An existing row with the same long URL is returned; a different long URL triggers the next salt.
3. **Insert and cache.** The row is committed, then the mapping is cached.

   ```python
   await cache_set(redis, f"link:{link.short_id}", longUrl)
   ```
4. **Redirect.** `get_link` checks Redis first, falls back to PostgreSQL, and the route returns a 302.
5. **Enqueue the click.** A background task appends the event to the `clicks` stream.
6. **Persist the click.** The worker reads batches from the consumer group, inserts into the `events` hypertable, and acknowledges entries.

   ```python
   resp = await redis.xreadgroup(GROUP, CONSUMER, {STREAM: ">"}, count=500, block=5000)
   ```

## Load Test Results

Measured with Locust on a single node. The production figures are projections, not measurements.

### Capacity Targets

| Metric | Value |
|--------|-------|
| MAU | 100,000,000 |
| DAU | 50,000,000 (DAU/MAU 0.5) |
| Read to write ratio | 100:1 |
| Short ID length | 7 characters |
| Keyspace | 3.52 trillion ($62^7$) |
| Target write QPS | 1,000 |
| Target read QPS | 100,000 |
| Target total QPS | 101,000 |

### Test Setup

| Item | Value |
|------|-------|
| Tool | Locust |
| Duration | 300 s (5 min) |
| Environment | Single-node Docker Compose |
| App server | FastAPI + Uvicorn (4 workers, `--no-access-log`) |
| Cache and stream | Redis 7 (Alpine, AOF enabled) |
| Async worker | Redis Streams consumer (`XREADGROUP`, batch size 500, `ON CONFLICT DO NOTHING`) |
| Database | TimescaleDB (PostgreSQL 17) |
| Configured read:write | 100:1 |
| Actual read:write | 99.3:1 |

### HTTP Performance

- Total requests: 440,987
- Sustained throughput: 1,469.96 req/s
- Failures: 0 (0.0% error rate)

| Endpoint | Requests | RPS | Traffic share | Errors |
|----------|----------|-----|---------------|--------|
| `GET /[short_id]` (redirect) | 436,591 | 1,455.3 | 99.0% | 0.0% |
| `POST /api/v1/links/shorten` | 4,396 | 14.65 | 1.0% | 0.0% |

Latency in milliseconds:

| Endpoint | p50 | p66 | p75 | p80 | p90 | p95 | p98 | p99 | p99.9 | max |
|----------|-----|-----|-----|-----|-----|-----|-----|-----|-------|-----|
| `GET /[short_id]` | 9 | 13 | 16 | 18 | 25 | 32 | 49 | 67 | 150 | 387 |
| `POST /api/v1/links/shorten` | 13 | 17 | 20 | 22 | 29 | 36 | 57 | 72 | 190 | 340 |
| Aggregated | 9 | 13 | 16 | 19 | 25 | 32 | 49 | 67 | 150 | 387 |

### Async Pipeline Health

| Metric | Value |
|--------|-------|
| Stream | `clicks` |
| Consumer group | `click_writers` |
| Active consumers | 1 |
| Entries read by worker | 430,305 |
| Sustained ingestion rate | 1,434.35 events/s |
| Pending (unacked) | 6 |
| Consumer lag | 6 |
| Drain efficiency | 99.997% |

### Horizontal Scaling Projection

| Metric | Value |
|--------|-------|
| Single-node read RPS | 1,455.3 |
| Target production read QPS | 100,000 |
| Estimated stateless nodes | 69 |

The estimate assumes linear scaling behind a load balancer with a shared Redis cluster and TimescaleDB. It was not measured.

### Resource Footprint

Memory limit per container: 7.748 GiB.

| Container | Memory | Mem % | Net I/O | Block I/O | PIDs |
|-----------|--------|-------|---------|-----------|------|
| `url-shortener-app-1` | 335.1 MiB | 4.22 | 234MB / 355MB | n/a | 160 |
| `my-postgres` | 235.3 MiB | 2.97 | 87.5MB / 26.5MB | 0B / 1.05GB | 22 |
| `my-redis` | 83.26 MiB | 1.05 | 293MB / 208MB | 1.22MB / 337MB | 6 |
| `url-shortener-worker-1` | 82.33 MiB | 1.04 | 116MB / 120MB | 0B / 19.9MB | 2 |

## Project Roadmap & Commit History

### Commit History

1. **Project setup** `83a5773`

   - FastAPI app skeleton, config, Postgres and Redis connections
   - Dockerfile, Docker Compose, uv dependencies
2. **URL shortening** `9bbb3f9`

   - Base62 hashing with salt retries
   - `Link` model, schemas, `POST /shorten`, redirect route
   - Redis caching and TimescaleDB image in Compose
3. **Analytics tracking** `c8e1ecd`

   - Click events via Redis Stream
   - `Event` hypertable model and stream worker

### Roadmap

- API key based authentication and authorization for integration into internal systems
- Dashboard UI for analytics
- Complete the analytics feature (currently in development)
