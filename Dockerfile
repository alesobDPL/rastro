# python:3.12-slim (3.12.16-slim-trixie), linux/amd64, resuelto el 2026-12-16
FROM python:3.12-slim@sha256:4a68d3169325c47e1bafbb86425220f03fbdff6f079a419e8d39407183288217
ARG VERSION
LABEL org.opencontainers.image.source="https://github.com/alesobDPL/rastro"
LABEL org.opencontainers.image.version="$VERSION"
LABEL org.opencontainers.image.licenses="Apache-2.0 AND CC-BY-4.0"

RUN --mount=type=bind,target=/tmp/rastro-build cd /tmp/rastro-build \
    && python -I -m pip install --no-cache-dir --require-hashes --no-deps -r requirements/image.lock
RUN --mount=type=bind,target=/tmp/rastro-build cd /tmp/rastro-build \
    && WHEEL="$(python -I docker/image/verify_wheel.py dist)" \
    && python -I -m pip install --no-cache-dir --no-deps "$WHEEL"
COPY LICENSE NOTICE /usr/share/doc/rastro/
RUN --mount=type=bind,target=/tmp/rastro-build cd /tmp/rastro-build \
    && python -I docker/image/third_party_notices.py --licenses-dir docker/image/licenses > /usr/share/doc/rastro/THIRD_PARTY_NOTICES.txt \
    && python -I docker/image/third_party_notices.py --check /usr/share/doc/rastro/THIRD_PARTY_NOTICES.txt

RUN groupadd --gid 10001 rastro \
    && useradd --uid 10001 --gid rastro --home-dir /home/rastro --create-home rastro
ENV HOME=/home/rastro
USER 10001
WORKDIR /work
ENTRYPOINT ["rastro"]
