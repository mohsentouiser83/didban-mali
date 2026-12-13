ARG DIDBAN_PYTHON_IMAGE=public.ecr.aws/docker/library/python:3.12-slim
FROM ${DIDBAN_PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app
RUN groupadd --system didban && useradd --system --gid didban --home /app didban

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
    && rm -rf /var/lib/apt/lists/*

COPY apps/api/requirements.txt ./
RUN pip install -r requirements.txt

COPY apps/api/didban ./didban
COPY apps/web/app/fonts/iranyekanx ./fonts/iranyekanx
RUN mkdir -p /data/private && chown didban:didban /data/private

USER didban
EXPOSE 8000
CMD ["uvicorn", "didban.api:app", "--host", "0.0.0.0", "--port", "8000"]
