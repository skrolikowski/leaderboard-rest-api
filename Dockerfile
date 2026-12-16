# syntax=docker/dockerfile:1

# Build an image with the Python 3.12 image
FROM python:3.12-slim

# Copy the `uv` and `uvx` binaries from the official uv image
# (pin a version, e.g. ghcr.io/astral-sh/uv:0.9.5, for reproducible builds)
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /uvx /bin/

WORKDIR /app

# uv settings:
# - compile .pyc files at install time for faster container startup
# - copy (not hardlink) packages from the cache mount into the venv
# - use the image's Python instead of downloading one
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

# Install the Python dependencies from uv.lock (replaces `pip install -r requirements.txt`).
# Only pyproject.toml and uv.lock are mounted, so this layer stays cached
# until your dependencies change, not every time you edit code.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

# Copy the current directory `.` in the project to the workdir `.` in the image
COPY . .

# Put the project's virtual environment on the PATH so `fastapi` is found
ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000

CMD ["fastapi", "run", "main.py", "--port", "8000"]