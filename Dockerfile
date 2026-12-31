# NOTE: HF Spaces 需要 port 7860，並需要 espeak + ffmpeg 系統套件（Aeneas 的依賴）
# 使用 multi-stage：先 build 前端，再組合成單一 Python image

# ── Stage 1: 前端 Build ──
FROM node:20-slim AS frontend-builder

WORKDIR /frontend
COPY web/frontend/package*.json ./
RUN npm ci
COPY web/frontend/ ./
RUN npm run build

FROM debian:bookworm-slim AS whisper-builder
RUN apt-get update && apt-get install -y --no-install-recommends cmake build-essential curl ca-certificates
WORKDIR /src
RUN curl -fsSL --retry 4 https://codeload.github.com/ggml-org/whisper.cpp/tar.gz/refs/tags/v1.8.2 -o src.tar.gz && \
    echo 'bcee25589bb8052d9e155369f6759a05729a2022d2a8085c1aa4345108523077  src.tar.gz' | sha256sum -c - && \
    tar xzf src.tar.gz --strip-components=1 && \
    cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DWHISPER_BUILD_TESTS=OFF && \
    cmake --build build -j 3 --target whisper-cli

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

ENV RSUBTITLE_ENGINE_BIN=/app/engine/whisper-cli RSUBTITLE_MODEL_PATH=/app/engine/breeze-asr-q5_k.bin \
    RSUBTITLE_PUBLIC_DEPLOYMENT=1 RSUBTITLE_AUTO_START_ENGINE=0 ASR_OFFLINE_ONLY=1
RUN mkdir -p /app/engine && \
    curl --retry 4 -fsSL "https://huggingface.co/kusema/breeze-asr-ggml/resolve/d810a4b3eff1e357083458e809f9a817d5e5f7d1/breeze-asr-q5_k.bin" -o "$RSUBTITLE_MODEL_PATH" && \
    echo "8efbf0ce8a3f50fe332b7617da787fb81354b358c288b008d3bdef8359df64c6  $RSUBTITLE_MODEL_PATH" | sha256sum -c -
COPY --from=whisper-builder /src/build/bin/whisper-cli /app/engine/whisper-cli
COPY --from=whisper-builder /src/LICENSE /app/engine/whisper-LICENSE
COPY core/ ./core/
COPY web/backend/ ./web/backend/
RUN espeak -w /tmp/smoke.wav "Hello world" && \
    python -c "from core.vad import session; from web.backend.asr import transcribe_audio; session(); assert transcribe_audio('/tmp/smoke.wav', 'eng')[2]"

# HF Spaces 要求 port 7860
EXPOSE 7860

# 以 /app 為 working dir，啟動 uvicorn
CMD ["uvicorn", "web.backend.main:app", "--host", "0.0.0.0", "--port", "7860"]
