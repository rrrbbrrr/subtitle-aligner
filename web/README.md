# rSubtitle 網頁版開發

一般使用及 Docker 部署請看[專案首頁](../README.md)。從儲存庫根目錄執行以下指令。原生開發環境需 Python 3.10、uv、Node.js 20、npm、FFmpeg、eSpeak 及其開發函式庫。

```sh
uv venv --python 3.10
source .venv/bin/activate
uv pip install numpy==1.26.4 setuptools==59.8.0 wheel==0.43.0
uv pip install --no-build-isolation aeneas==1.7.3.0
uv pip install -r web/backend/requirements.txt httpx
uv pip install --no-deps silero-vad==6.2.0
(cd web/frontend && npm ci && npm run build)
python -m unittest discover -s tests -v
```

Apple Silicon 使用 Homebrew 時，可在安裝 Aeneas 前執行 `export LIBRARY_PATH="$(brew --prefix espeak)/lib"`。

## 本機推論

將 `RSUBTITLE_ENGINE_BIN` 設為 whisper-cli 的絕對路徑，`RSUBTITLE_MODEL_PATH` 設為 Breeze Q5_K 模型檔案的絕對路徑。原始碼版本、模型來源與校驗碼見 [Dockerfile](../Dockerfile)。執行 `python -m uvicorn web.backend.main:app --host 127.0.0.1 --port 7860`。

原生本機開發模式可使用伺服器端紀錄。對外提供服務時務必設定 `RSUBTITLE_PUBLIC_DEPLOYMENT=1`，阻止共用紀錄讀寫。Docker 預設已啟用此限制。請勿將音訊、逐字稿、字幕、模型或金鑰提交到儲存庫。
