---
title: rSubtitle
emoji: 🎵
colorFrom: blue
colorTo: indigo
sdk: docker
pinned: false
short_description: 語音強制對齊工具，上傳音訊與文字稿即可自動生成 SRT 字幕
---

# rSubtitle 2.1

網頁版支援語音轉錄、逐字稿對齊、波形校稿與 SRT 匯出。公開 Space 使用 CPU 版 [Breeze-ASR-25 INT8](https://huggingface.co/phate334/Breeze-ASR-25-int8-CT2)，辨識結果可能和 Mac 版不同。上傳的音訊與逐字稿會送到 Space 處理，請勿上傳機密素材。歷史紀錄只保留於目前瀏覽器，使用共用電腦時請清除紀錄。

## 既有專案結構

桌面版與[網頁版](web/README.md)共用 `core/aligner.py`。提供音訊與一行一句的純文字稿，Aeneas 依原順序輸出 SRT。建議使用 UTF-8。沿用 UTF-8、UTF-8-SIG、Big5、GBK 的解碼順序，部分 GBK 位元組也能以 Big5 解碼，若出現亂碼請先轉為 UTF-8。

## 本機開發

需要 Python 3.10、uv、Node.js、npm、FFmpeg（含 ffprobe）、eSpeak 與其開發函式庫。從儲存庫根目錄執行。Aeneas 的原生擴充使用舊版 numpy.distutils，因此先安裝相容的建置工具。

```sh
uv venv --python 3.10
source .venv/bin/activate
uv pip install numpy==1.26.4 setuptools==59.8.0 wheel==0.43.0
# Apple Silicon 使用 Homebrew 時先執行 export LIBRARY_PATH="$(brew --prefix espeak)/lib"
uv pip install --no-build-isolation aeneas==1.7.3.0
uv pip install -r desktop/backend/requirements.txt -r web/backend/requirements.txt httpx pyinstaller
(cd desktop/frontend && npm ci && npm run build)
(cd web/frontend && npm ci && npm run build)
python -m unittest discover -s tests -v
```

測試以 eSpeak 即時產生普通英語語音，在暫存目錄比對兩版上傳、桌面路徑與儲存結果。請勿提交音檔、文字稿、字幕或金鑰。

## 桌面版

執行 `desktop/backend/build_app.sh`，開啟 `desktop/backend/dist/音頻對齊字幕系統.app`。開發時可在另一個終端執行 `npm --prefix desktop/frontend run dev`，再從已啟用虛擬環境的根目錄執行 `PYTHONPATH=. python desktop/backend/gui.py`。桌面 API 的 `/align` 支援上傳與本機路徑，原生對話框及儲存功能僅供本機使用，請勿對外開放。

## 網頁版與 Hugging Face Spaces

執行 `python -m uvicorn web.backend.main:app --port 7860`，開啟 http://127.0.0.1:7860 。網頁版提供 `/api/health` 與 `/api/align`，後者使用 multipart 欄位 `audio_file`、`txt_file` 與 `language`（預設 cmn）。

Docker Space 使用根目錄 README 的 metadata 與 Dockerfile，建置內容為 web 與 core。部署時須保留根目錄結構。先驗收，再另行發布至 Space。

```sh
docker build -t subtitle-aligner .
docker run --rm -p 127.0.0.1:7860:7860 subtitle-aligner
```
