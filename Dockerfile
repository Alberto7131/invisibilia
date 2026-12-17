FROM python:3.13-slim AS build
WORKDIR /src
COPY pyproject.toml README.md LICENSE AUTHORS ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.13-slim
COPY --from=build /install /usr/local
RUN useradd --create-home --uid 10001 invisibilia \
    && mkdir /data && chown invisibilia /data
USER invisibilia
ENV INVISIBILIA_DATA_DIR=/data \
    INVISIBILIA_HOST=0.0.0.0 \
    INVISIBILIA_PORT=8480 \
    PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8480
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8480/healthz', timeout=3).status == 200 else 1)"
CMD ["invisibilia", "serve"]
