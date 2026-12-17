# syntax=docker/dockerfile:1
# Один образ для api, migrate и worker: команда запуска задаётся в Compose.
# Решения (база, pip и apt, порог размера) — docs/architecture/deployment-notes.md.

# ───────── Этап 1: сборка ─────────
# uv и его кеш нужны только здесь: в образ исполнения попадает готовое окружение.
FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Зависимости — отдельным слоем, до кода: слой переиспользуется, пока
# pyproject.toml и uv.lock не менялись. Кеш uv — монтированием: он ускоряет
# установку при правке зависимостей и не остаётся ни в одном слое.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

COPY README.md ./
COPY src/ ./src/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# ───────── Этап 2: исполнение ─────────
# Та же версия Debian (trixie), что у сборочного этапа: окружение собрано
# под этот Python и эту стандартную библиотеку C (glibc).
FROM python:3.13-slim-trixie AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

# Одним слоем:
# - исправления безопасности Debian, вышедшие после сборки базового образа
#   (глибц, OpenSSL и другие: иначе они ждут его пересборки);
# - pip удаляется: сервису он не нужен, а его встроенные библиотеки (urllib3,
#   msgpack) дают находки проверки на уязвимости. Размер это не уменьшает:
#   файлы остаются в нижнем слое базы, но в образе исполнения их нет;
# - пользователь создаётся до копирования: владелец задаётся при копировании,
#   без отдельного слоя chown -R со второй копией всех файлов.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall --yes --root-user-action=ignore pip \
    && groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid appuser --create-home --shell /usr/sbin/nologin appuser

WORKDIR /app

# Из сборочного этапа — только окружение: uv, его кеш и исходники остаются там.
# Проект установлен в окружение не ссылкой на src/ (--no-editable), а копией.
COPY --from=builder --chown=appuser:appuser /app/.venv /app/.venv

# Миграции едут в образе: развёртывание применяет alembic upgrade head этим же
# образом. Меняются реже кода, поэтому раньше него.
COPY --chown=appuser:appuser alembic.ini ./
COPY --chown=appuser:appuser migrations/ ./migrations/

USER appuser

# Проверка живости без curl и wget: в образе их нет, Python есть.
# У worker она отключена в Compose: обработчик HTTP не слушает.
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2).status == 200 else 1)"]

# Вшивается при сборке: sha-<7 знаков коммита>. compose.prod.yaml его не задаёт,
# поэтому /version показывает то, что действительно внутри образа.
ARG APP_VERSION=0.0.0-dev
ENV APP_VERSION=$APP_VERSION

EXPOSE 8080
CMD ["python", "-m", "booking"]
