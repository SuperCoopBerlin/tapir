# syntax=docker/dockerfile:1
FROM python:3.14 AS base
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=on \
    PIP_DEFAULT_TIMEOUT=100
ENV POETRY_VIRTUALENVS_IN_PROJECT=true \
    POETRY_VIRTUALENVS_CREATE=true \
    POETRY_NO_INTERACTION=1


RUN apt-get update \
    && apt-get install --no-install-recommends -y \
    build-essential \
    curl \
    gettext \
    libharfbuzz-subset0 \
    libldap2-dev \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libpq-dev \
    libsasl2-dev

RUN pip install poetry==2.5.1 --only-binary :all:

RUN apt-get clean && rm -rf /var/lib/apt/lists/*


FROM base AS builder

WORKDIR /app
COPY poetry.lock pyproject.toml ./
ENV PATH="/app/.venv/bin:$PATH"

RUN POETRY_INSTALLER_ONLY_BINARY=:all: \
    POETRY_INSTALLER_NO_BINARY=python-ldap,psycopg2 \
    poetry install --only main --no-root


FROM base AS dev

WORKDIR /app
COPY poetry.lock pyproject.toml ./

RUN POETRY_INSTALLER_ONLY_BINARY=:all: \
    POETRY_INSTALLER_NO_BINARY=python-ldap,psycopg2 \
    poetry install --no-root

ENV PATH="/app/.venv/bin:$PATH"

COPY Makefile manage.py ./
COPY tapir ./tapir

RUN SECRET_KEY=build-only poetry run python manage.py compilemessages


FROM python:3.14-slim AS prod
ARG ARG_VERSION
ENV TAPIR_VERSION=${ARG_VERSION}
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

RUN apt-get update \
    && apt-get install --no-install-recommends -y \
    gettext \
    libharfbuzz-subset0 \
    libldap2-dev \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libpq-dev \
    libsasl2-dev \
    openssh-client \
    && rm -rf /var/lib/apt/lists/* } && \
    groupadd --gid 1001 appuser && \
    useradd --uid 1001 --gid 1001 -m appuser

WORKDIR /app

COPY --from=builder --chmod=755  /app/.venv /app/.venv
COPY --chown=root:root --chmod=755  manage.py ./
COPY --chown=root:root --chmod=755 dist ./dist
COPY --chown=root:root --chmod=755 tapir ./tapir

RUN SECRET_KEY=build-only python manage.py compilemessages

USER appuser
