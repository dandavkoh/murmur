# murmur-asr image: faster-whisper + pyannote on the GPU. Models are NOT in the image (volume /models).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.10 /uv /usr/local/bin/uv

# ctranslate2 (faster-whisper) loads cuBLAS 12 / cuDNN 9 from the wheels torch already ships.
# HF_HOME: Hugging Face (incl. the xet download cache) writes into the volume, the user has no home.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1 PYTHONUNBUFFERED=1 HF_HOME=/models/hf \
    PATH="/app/.venv/bin:$PATH" \
    LD_LIBRARY_PATH=/app/.venv/lib/python3.12/site-packages/nvidia/cublas/lib:/app/.venv/lib/python3.12/site-packages/nvidia/cudnn/lib
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home-dir /nonexistent --shell /usr/sbin/nologin asr \
    && mkdir /models && chown asr:asr /models
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --group gpu

COPY app/ ./app/

# A fresh named volume mounted on /models inherits this owner.
USER asr
VOLUME /models
EXPOSE 8000
# Healthy only once the models are loaded (the first start downloads them).
HEALTHCHECK --interval=30s --timeout=5s --start-period=15m --retries=3 CMD ["python", "-c", "\
import json, os, urllib.request as u; k = os.environ.get('ASR_API_KEY'); \
r = u.Request('http://localhost:8000/health', headers={'Authorization': f'Bearer {k}'} if k else {}); \
raise SystemExit(0 if json.load(u.urlopen(r, timeout=3))['ready'] else 1)"]
# One process: the GPU lock and the jobs live in it.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "5"]
