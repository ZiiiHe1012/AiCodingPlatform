# Keep the trusted web/queue process separate from the grading image.
FROM docker:29-cli AS client
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    DOCKER_HOST=unix:///run/codelab-docker.sock \
    CODELAB_DATABASE=/var/lib/codelab/data/codelab.sqlite3 \
    CODELAB_BACKUP_DIR=/var/lib/codelab/backups
WORKDIR /opt/codelab
COPY requirements.txt ./
COPY deploy/requirements.txt deploy/
RUN python -m pip install --no-cache-dir --disable-pip-version-check -r deploy/requirements.txt \
    && groupadd --gid 10001 codelab \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin codelab \
    && install -d -m 0700 -o codelab -g codelab /var/lib/codelab/data /var/lib/codelab/backups

COPY --from=client /usr/local/bin/docker /usr/local/bin/docker
COPY --chmod=644 deploy/check-runner.sh deploy/web-entrypoint.sh deploy/web-check.py deploy/web-bridge.py deploy/
COPY --chmod=644 app.py ./
COPY --chmod=go+rX backend/ backend/
COPY --chmod=go+rX dist/ dist/
USER 10001:10001
ENTRYPOINT ["/bin/sh", "/opt/codelab/deploy/web-entrypoint.sh"]
CMD ["serve-production"]
HEALTHCHECK --start-period=45s --interval=15s --start-interval=2s --timeout=5s --retries=3 \
    CMD ["python", "deploy/web-check.py", "health"]
