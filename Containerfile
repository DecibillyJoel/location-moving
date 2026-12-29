FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLACES_HOME=/work

WORKDIR /work

RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 libbz2-1.0 zlib1g \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml README.md LICENSE ./
COPY tool ./tool
RUN pip install --no-cache-dir --no-deps .

RUN useradd --create-home --uid 10001 places \
    && mkdir -p /work/data /work/reports \
    && chown -R places:places /work
USER places

VOLUME ["/work/data", "/work/reports"]
ENTRYPOINT ["places"]
