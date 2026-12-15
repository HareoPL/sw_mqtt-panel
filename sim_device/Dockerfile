FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

COPY sim_device/requirements.txt sim_device/requirements.txt
RUN pip install --no-cache-dir --no-deps -r sim_device/requirements.txt

COPY sim_device/__init__.py sim_device/__init__.py
COPY sim_device/__main__.py sim_device/__main__.py
COPY sim_device/adapters sim_device/adapters
COPY sim_device/api sim_device/api
COPY sim_device/domain sim_device/domain
COPY sim_device/ports sim_device/ports
COPY contracts/topics.json contracts/topics.json

USER 10001:10001

CMD ["python", "-m", "sim_device"]
