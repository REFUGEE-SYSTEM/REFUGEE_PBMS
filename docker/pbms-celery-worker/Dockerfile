FROM python:3.12.11-alpine3.22@sha256:efcdfa6a6b2fd2afb9c7dfa9a5b288a6f68338b5cfdebe6b637d986067d85757

ARG FASTAPI_COMMON_REF=1.1.7

RUN apk add --no-cache --virtual .build-deps gcc libc-dev linux-headers make \
 && apk add --no-cache bash git gettext libpq-dev libffi-dev openssl-dev

WORKDIR /app

RUN pip install --upgrade pip setuptools && \
    pip install --no-cache-dir \
        "greenlet==3.5.6" \
        "jinja2==3.1.6" \
        "packaging==26.4" \
        "psycopg[binary]==3.3.9" \
        "openg2p-fastapi-common==1.1.6" \
        "openg2p-fastapi-auth==1.1.6" \
        "openg2p-fastapi-auth-models==1.1.6"

COPY vendor/pbms/openg2p-g2p-bridge-models /src/openg2p-g2p-bridge-models
COPY vendor/pbms/openg2p-bg-task-models /src/openg2p-bg-task-models
COPY vendor/pbms/openg2p-pbms-models /src/openg2p-pbms-models
COPY vendor/pbms/openg2p-bg-task-registry-adapters /src/openg2p-bg-task-registry-adapters
COPY vendor/pbms/openg2p-bg-task-celery-workers /src/openg2p-bg-task-celery-workers

RUN pip install --no-cache-dir \
        /src/openg2p-g2p-bridge-models \
        /src/openg2p-bg-task-models \
        /src/openg2p-pbms-models \
        /src/openg2p-bg-task-registry-adapters \
        /src/openg2p-bg-task-celery-workers

RUN apk del --no-network .build-deps

ENV PYTHONUNBUFFERED=1

CMD ["celery", "-A", "openg2p_bg_task_celery_workers.main.celery_app", "worker", "-Q", "bg_task_worker_queue", "--loglevel=info"]
