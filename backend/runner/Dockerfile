FROM node:22-bookworm-slim AS javascript
WORKDIR /opt/codelab/js
COPY --chmod=0644 package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM python:3.9.25-slim-bookworm AS benchmarks
# Some pinned Python 3.9 packages only ship source distributions on ARM64.
ARG TARGETARCH
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    if [ "$TARGETARCH" = arm64 ]; then \
        sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
        && apt-get -o Acquire::Retries=4 update \
        && apt-get -o Acquire::Retries=4 install -y --no-install-recommends g++ libudunits2-dev; \
    fi
COPY upstream/requirements.txt /tmp/benchmark-requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m venv --copies /opt/codelab/benchmark \
    && UDUNITS2_XML_PATH=/usr/share/xml/udunits/udunits2.xml \
       /opt/codelab/benchmark/bin/pip install -r /tmp/benchmark-requirements.txt

FROM python:3.12-slim-bookworm
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=4 update \
    && apt-get -o Acquire::Retries=4 install -y --no-install-recommends chromium fonts-wqy-zenhei libgomp1 libudunits2-0
RUN pip install --no-cache-dir pytest==8.3.5
COPY --from=javascript /usr/local/bin/node /usr/local/bin/node
COPY --from=javascript /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm
COPY --from=javascript /opt/codelab/js /opt/codelab/js
COPY --from=benchmarks /usr/local/lib/libpython3.9.so.1.0 /usr/local/lib/
COPY --from=benchmarks /usr/local/lib/python3.9 /usr/local/lib/python3.9
COPY --from=benchmarks /opt/codelab/benchmark /opt/codelab/benchmark
RUN ldconfig && /opt/codelab/benchmark/bin/python -c 'import ssl, pytest, mpmath, cf_units, bottleneck, cartopy, cftime'

# Extract in the final stage so BuildKit doesn't keep two expanded copies of the projects.
WORKDIR /opt/codelab/upstream
RUN --mount=type=bind,source=upstream,target=/archives \
    cp /archives/*.tar.gz /archives/SHA256SUMS /archives/*-verified.tar.xz /archives/verified.sha256 /archives/registry.json . \
    && chmod 0644 registry.json \
    && sed -i 's/\r$//' SHA256SUMS verified.sha256 \
    && sha256sum -c SHA256SUMS && sha256sum -c verified.sha256 \
    && mkdir pytest sympy \
    && tar -xzf pytest-dev__pytest-10356.tar.gz -C pytest && tar -xzf sympy__sympy-18199.tar.gz -C sympy \
    && python -c "import glob,tarfile; [tarfile.open(p).extractall(filter='data') for p in glob.glob('*-verified.tar.xz')]" \
    && cp /opt/codelab/benchmark/lib/python3.9/site-packages/_pytest/_version.py pytest/src/_pytest/ \
    && cp /opt/codelab/benchmark/lib/python3.9/site-packages/_pytest/_version.py E1033/src/_pytest/ \
    && cp /opt/codelab/benchmark/lib/python3.9/site-packages/_pytest/_version.py E1034/src/_pytest/ \
    && rm -- *.tar.gz *-verified.tar.xz
WORKDIR /
COPY --chmod=0644 entry.py verified.py preview.cjs /opt/codelab/
COPY --chmod=0644 js-entry.mjs vitest.config.mjs /opt/codelab/js/
ENV HOME=/tmp/home npm_config_cache=/tmp/npm-cache CI=1
USER 65534:65534
ENTRYPOINT ["python", "-I", "/opt/codelab/entry.py"]
