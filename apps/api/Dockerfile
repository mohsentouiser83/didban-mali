ARG DIDBAN_PYTHON_IMAGE=public.ecr.aws/docker/library/python:3.12-slim
FROM ${DIDBAN_PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app
RUN groupadd --system didban && useradd --system --gid didban --home /app didban

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY didban ./didban
RUN mkdir -p /data/private && chown didban:didban /data/private

USER didban
EXPOSE 8000
CMD ["uvicorn", "didban.api:app", "--host", "0.0.0.0", "--port", "8000"]
