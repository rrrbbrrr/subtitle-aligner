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
FROM python:3.10-slim

# 安裝 Aeneas 所需的系統套件
RUN apt-get update && apt-get install -y --no-install-recommends \
    espeak \
    espeak-ng \
    libespeak-dev \
    libespeak-ng-dev \
    ffmpeg \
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

# 複製後端程式碼
COPY core/ ./core/
COPY web/backend/ ./web/backend/

# HF Spaces 要求 port 7860
EXPOSE 7860

# 以 /app 為 working dir，啟動 uvicorn
CMD ["uvicorn", "web.backend.main:app", "--host", "0.0.0.0", "--port", "7860"]
