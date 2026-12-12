FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        binutils \
        build-essential \
        curl \
        gdal-bin \
        libcairo2-dev \
        libgdal-dev \
        libgeos-dev \
        libpq-dev \
        libproj-dev \
        pkg-config \
        gettext \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements /tmp/requirements
RUN pip install --upgrade pip \
    && pip install --retries 10 --timeout 120 -r /tmp/requirements/production.txt

COPY backend /app
RUN chmod +x /app/entrypoint.sh \
    && DJANGO_SETTINGS_MODULE=config.settings.production \
       DJANGO_SECRET_KEY=collectstatic-build-key \
       ALLOWED_HOSTS=localhost \
       python manage.py collectstatic --noinput

EXPOSE 8000

CMD ["/app/entrypoint.sh"]
