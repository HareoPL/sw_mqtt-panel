FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PANEL_HOST=0.0.0.0 \
    PANEL_PORT=8000

WORKDIR /app

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

COPY panel/requirements.txt panel/requirements.txt
RUN pip install --no-cache-dir --no-deps -r panel/requirements.txt

COPY panel/__init__.py panel/__init__.py
COPY panel/app panel/app
COPY panel/static panel/static
COPY contracts/topics.json contracts/topics.json

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=2s --timeout=2s --start-period=2s --retries=15 \
    CMD ["python", "-c", "import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/', timeout=2); raise SystemExit(0 if r.status == 200 else 1)"]

CMD ["python", "-m", "panel.app"]
