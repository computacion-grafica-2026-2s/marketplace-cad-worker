FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH
RUN pip install --no-cache-dir uv==0.13.9
WORKDIR /app
# Dependencies first so that code changes do not invalidate this layer.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
# Then the package itself, installed (not editable) so that "python -m mock_worker" works from any directory.
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable
RUN useradd --system --uid 10001 --no-create-home app
USER app
CMD ["python", "-m", "mock_worker"]
