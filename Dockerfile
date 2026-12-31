# NOTE: HF Spaces 需要 port 7860，並需要 espeak + ffmpeg 系統套件（Aeneas 的依賴）
# 使用 multi-stage：先 build 前端，再組合成單一 Python image

# ── Stage 1: 前端 Build ──
FROM node:20-slim AS frontend-builder

WORKDIR /frontend
COPY web/frontend/package*.json ./
RUN npm ci
COPY web/frontend/ ./
RUN npm run build

# ── Stage 2: 後端 + 合併 ──
FROM python:3.10-slim-bookworm

# 安裝 Aeneas 所需的系統套件
RUN apt-get update && apt-get install -y --no-install-recommends \
    espeak \
    espeak-ng \
    libespeak-dev \
    libespeak-ng-dev \
    ffmpeg curl ca-certificates libgomp1 \
    build-essential \
    python3-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 從 Stage 1 複製前端 build 產出
COPY --from=frontend-builder /frontend/dist ./web/frontend/dist

# 安裝 Python 依賴
COPY web/backend/requirements.txt ./
# NOTE: aeneas 需要 numpy 在安裝時就存在，所以先單獨安裝 numpy
RUN pip install --no-cache-dir numpy==1.26.4 setuptools==59.8.0 wheel==0.43.0
RUN pip install --no-cache-dir --no-build-isolation aeneas==1.7.3.0
RUN pip install --no-cache-dir -r requirements.txt
# Only use the bundled ONNX weights, without PyTorch.
RUN pip install --no-cache-dir --no-deps silero-vad==6.2.0

# 複製後端程式碼
COPY core/ ./core/
COPY web/backend/ ./web/backend/

# Standalone CPU runtime. Fetch only the pinned CT2 artifacts at build time.
RUN pip install --no-cache-dir faster-whisper==1.2.1 ctranslate2==4.6.0
ENV WHISPER_MODEL_DIR=/app/breeze RSUBTITLE_PUBLIC_DEPLOYMENT=1 ASR_OFFLINE_ONLY=1 HF_HUB_OFFLINE=1
RUN mkdir -p "$WHISPER_MODEL_DIR" && cd "$WHISPER_MODEL_DIR" && \
    for f in config.json tokenizer.json vocabulary.json preprocessor_config.json LICENSE model.bin; do \
      curl --retry 4 -fsSL "https://huggingface.co/phate334/Breeze-ASR-25-int8-CT2/resolve/94e2fbe7140d7b8094e47352ad0e8a338c4317c6/$f" -o "$f" || exit 1; \
    done && echo '2717d6523ece56561eac975d080e3d8d9e42dfb857de77f4c4a9c26069e48fce  model.bin' | sha256sum -c -
RUN python -c "from core.vad import session; from web.backend.asr import _cpu_model; session(); _cpu_model()"

# HF Spaces 要求 port 7860
EXPOSE 7860

# 以 /app 為 working dir，啟動 uvicorn
CMD ["uvicorn", "web.backend.main:app", "--host", "0.0.0.0", "--port", "7860"]
