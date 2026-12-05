FROM python:3.13.18-bookworm

# Consider pinning a specific uv version instead of latest
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /code

# Dependencies first, so this layer stays cached when only code changes
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
RUN uv sync --frozen --no-dev

# Make the commands installed in the venv (such as fastapi) available
ENV PATH="/code/.venv/bin:$PATH"

EXPOSE 8000

CMD ["sh", "-c", "exec fastapi run src/main.py --port ${PORT:-8000}"]