# 音頻字幕自動對齊系統 (Subtitle Aligner)

這是一個基於 **Aeneas** 強制對齊技術（Forced Alignment）開發的自動化工具，旨在將「純文字稿」與「音頻檔案」進行毫秒級精度的對齊，並自動生成包含時間戳的 SRT 字幕檔案。

本專案支援 **桌面版 (macOS/Windows)** 原生體驗與 **網頁版 (Web/Docker)** 部署。

---

## 🛠 技術架構

*   **後端 (Backend)**: [FastAPI](https://fastapi.tiangolo.com/) (Python) - 高性能異步傳輸與 Aeneas 邏輯調度。
*   **前端 (Frontend)**: [React](https://react.dev/) + [Vite](https://vitejs.dev/) + [TypeScript](https://www.typescriptlang.org/) - 現代化響應式介面設計。
*   **桌面整合**: [pywebview](https://pywebview.flowrl.com/) - 串接 OS 原生檔案對話框（Open/Save Dialog）。
*   **對齊核心**: [Aeneas](https://github.com/readbeyond/aeneas) - 提供語音與文本的強制對齊算法。
*   **封裝打包**: [PyInstaller](https://www.pyinstaller.org/) - 將 Python 與 React 編譯產出封裝成單一執行檔。

---

## 🚀 製作各項步驟詳細說明

本應用的開發與封裝流程分為以下五個主要階段：

### 1. 核心對齊邏輯開發
*   **Aeneas 集成**：研究 Aeneas 的 Task 與 ExecuteTask API。確保程式能接收不同語言（如 cmn, eng）並輸出符合 SRT 格式的結果。
*   **編碼相容性處理**：實作自動編碼偵測（偵測 UTF-8, Big5, GBK），確保從各種作業系統匯入的純文字稿不會產生亂碼。
*   **暫存管理**：使用 Python 的 `tempfile` 在處理期間存儲音檔與文本，並確保在任務完成後自動清理環境。

### 2. FastAPI 後端 API 設計
*   **對齊接口 (`/align`)**：支援上傳音檔與文字（File Upload），同時也支援接收本機絕對路徑（供桌面版使用）。
*   **原生視窗接口 (`/dialog`)**：設計一組特殊的 API，當前端呼叫時，後端會觸發 pywebview 開啟作業系統原生的「開啟檔案」或「儲存檔案」視窗，解決傳統網頁版對路徑存取權限的限制。
*   **CORS 配置**：啟用跨來源資源共享，確保開發環境中的 Vite 預覽版能順利與伺服器溝通。

### 3. React 前端介面開發
*   **現代化美學設計**：採用 **Glassmorphism (玻璃擬態)** 風格，配合動態微型動畫與漸層背景，提供高級的視覺體驗。
*   **拖拽上傳系統**：實作簡單直觀的檔案拖放區域，並即時回饋預覽資訊。
*   **狀態與錯誤處理**：實作進度條與錯誤提示機制，妥善處理 Aeneas 執行期間可能產生的語音格式錯誤或超時問題。

### 4. 桌面版整合 (pywebview)
*   **雙執行緒運行**：開發 `gui.py` 入口點，在一个線程中啟動 FastAPI 服務，另一個線程啟動 pywebview 視窗載入前端。
*   **通訊橋樑**：透過全局變量 `native_window` 儲存視窗實體，讓 API 端點能隨時呼叫 `create_file_dialog`。

### 5. 跨平台打包封裝
*   **前端編譯**：執行 `npm run build` 產生高壓縮的靜態資源。
*   **PyInstaller 腳本設計**：
    *   撰寫 `.spec` 檔案或 `build_app.sh` 腳本。
    *   **隱藏依賴處理**：手動加入 `torch`, `transformers`, `nltk` 等複雜套件的 hidden-imports。
    *   **靜態資源封裝**：將 `frontend/dist` 與 `nltk_data` 封裝入應用程式執行目錄 (`_MEIPASS`)。
*   **Icon 與 Bundle 配置**：設定專屬的圖示與 macOS App Bundle 標識。

---

## 📦 如何開始

### 本地開發

1.  **安裝 Python 依賴**:
    ```bash
    pip install -r backend/requirements.txt
    ```
2.  **安裝前端依賴**:
    ```bash
    cd frontend && npm install
    ```
3.  **啟動開發版**:
    *   後端: `python backend/main.py`
    *   前端: `cd frontend && npm run dev`

### 建立發布版 (Desktop App)

執行我們備好的自動化指令：
```bash
./backend/build_app.sh
```
打包完成後，產出物將位於 `backend/dist/音頻對齊字幕系統.app`。

### 使用 Docker 部署

```bash
docker build -t subtitle-aligner .
docker run -p 7860:7860 subtitle-aligner
```
