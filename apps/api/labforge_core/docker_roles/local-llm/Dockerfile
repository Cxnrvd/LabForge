FROM ollama/ollama:0.12.3 AS ollama

FROM ubuntu:24.04

LABEL org.opencontainers.image.title="labforge local-llm" \
      org.opencontainers.image.description="Ollama with a small chat model and an embedding model already inside, so the lab needs no API key and no download while it runs"

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Only the processor libraries. The graphics card ones are over 2 GB, and the lab does not use them.
COPY --from=ollama /usr/bin/ollama /usr/bin/ollama
COPY --from=ollama /usr/lib/ollama/libggml* /usr/lib/ollama/

# The models are part of the image. A lab that is destroyed and built again reuses them.
ENV OLLAMA_MODELS=/models OLLAMA_HOST=0.0.0.0:11434
RUN ollama serve >/tmp/serve.log 2>&1 & \
    for i in $(seq 1 30); do ollama list >/dev/null 2>&1 && break; sleep 1; done; \
    ollama pull llama3.2:1b >/tmp/pull.log 2>&1 && ollama pull all-minilm >>/tmp/pull.log 2>&1 \
    || { tail -c 1000 /tmp/pull.log; exit 1; }; \
    ollama list | grep -q '^llama3.2:1b' && ollama list | grep -q '^all-minilm'

EXPOSE 11434
ENTRYPOINT ["ollama"]
CMD ["serve"]
