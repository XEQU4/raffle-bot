FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /bot
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 DATABASE_PATH=/bot/data/raffle.db

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY raffle ./raffle

CMD ["uv", "run", "--no-dev", "python", "-m", "raffle"]
