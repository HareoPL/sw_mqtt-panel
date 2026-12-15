FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258
RUN apt-get update \
    && apt-get install -y --no-install-recommends git make gcc libc6-dev nodejs \
    && rm -rf /var/lib/apt/lists/*
COPY test-requirements.txt /tmp/test-requirements.txt
RUN pip install --no-cache-dir -r /tmp/test-requirements.txt \
    && rm -f /tmp/test-requirements.txt
ENV LANG=C.UTF-8 LC_ALL=C.UTF-8
WORKDIR /work
CMD ["sh", "-c", "make test-pr-safe"]
