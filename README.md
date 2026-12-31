---
title: rSubtitle
emoji: 🎙️
colorFrom: blue
colorTo: indigo
sdk: docker
pinned: false
short_description: 語音轉錄、字幕對齊與校稿工作站。從錄音到 SRT，在瀏覽器完成。
---

# rSubtitle

**從錄音到字幕，讓每一次校稿都有跡可循。**

Speech transcription · Subtitle alignment · Timeline editing

為訪談、專題報導與影音後製設計的網頁字幕工作站。整合語音辨識、逐字稿時間對齊及波形編輯，讓你專注在內容，而不是來回切換工具。

[**立即使用網頁版 →**](https://rrrbbrrr-subtitle-aligner.hf.space/) ｜ [Hugging Face](https://huggingface.co/spaces/rrrbbrrr/subtitle-aligner) ｜ [本機部署](#本機部署)

## 兩種方式，同一套字幕工作流

| 語音轉錄 | 字幕對齊 |
| :--- | :--- |
| 手上只有錄音，需要建立第一版字幕。 | 已經有校訂好的文字稿，只需要補上時間碼。 |
| 匯入音訊，選擇「開始轉錄」。 | 匯入音訊與 TXT 文字稿，選擇「開始對齊」。 |

對齊模式以你提供的原文為準，不重新改寫文字。建議使用 UTF-8 文字稿，每行代表一句字幕。兩種模式可切換，編輯內容會保留；只有按下開始按鈕才會送出工作。

## 不只是轉錄，更是一個校稿工作站

- **中文語音辨識**：採用 Breeze-ASR-25 Q5_K 模型，適用於中文及台灣華語錄音。
- **對齊與人聲偵測**：比對校訂稿與語音時間，盡量避開非語音區段及停頓。
- **逐句校訂**：直接修改字幕、搜尋文字或編號，也能分割、合併與刪除句子。
- **波形時間軸**：試聽、拖曳字幕起訖點，或以毫秒時間碼直接調整。
- **保留編輯成果**：手動修改時間後自動鎖定，支援儲存校稿記錄與 SRT 匯出。

### 讓字幕跟著聲音走

1. 匯入音訊，依素材選擇語音轉錄或字幕對齊。
2. 在字幕清單選取句子試聽。空白鍵可播放或暫停，編輯文字時仍可輸入空格。
3. 透過波形拖曳整句或單側邊界，拖曳兩句之間的 ↔ 可同步調整前後句並保留原有停頓。
4. 完成文字與時間碼校訂後，儲存並匯出 SRT，接續剪輯流程。

> 語音辨識及自動對齊仍需要人工驗收。遇到台語、多人重疊說話、長段配樂或較長的錄音，請優先檢查標示「待檢查」的句子，但其他句子也可能需要校正。

## 網頁使用與本機部署

| | 公開網頁版 | 本機部署 |
| :--- | :--- | :--- |
| 使用方式 | 開啟瀏覽器即可使用 | 自行安裝 Docker 並啟動 |
| 模型 | Breeze-ASR-25 Q5_K | Breeze-ASR-25 Q5_K |
| 處理位置 | Hugging Face Space | 自己的電腦 |
| 適合情境 | 一般錄音、快速試用 | 未公開訪談或敏感素材 |

推論速度取決於可用運算資源；公開免費 CPU 處理長音檔可能需要較久。

公開網頁版會將轉錄或對齊所需的音訊及文字稿傳送到 Hugging Face Space 處理。伺服器共用歷史紀錄已停用，字幕紀錄保存在目前瀏覽器；重新整理後試聽時，需重新選取原音檔。重要成果務必下載 SRT，共用電腦使用後請清除紀錄。

## 本機部署

安裝 Docker 後，在終端機執行：

```sh
git clone https://github.com/rrrbbrrr/subtitle-aligner.git
cd subtitle-aligner
docker build -t rsubtitle .
docker run --rm -p 127.0.0.1:7860:7860 rsubtitle
```

建置完成後，開啟 [http://127.0.0.1:7860](http://127.0.0.1:7860) 即可使用。首次建置需要連網下載依賴、推論引擎與模型，後續可於本機處理音訊，不需安裝或開啟 Vibe。

## 技術架構

| 功能 | 技術 |
| :--- | :--- |
| 語音辨識 | [Breeze-ASR-25](https://huggingface.co/MediaTek-Research/Breeze-ASR-25) · [Q5_K 權重](https://huggingface.co/kusema/breeze-asr-ggml) · [whisper.cpp](https://github.com/ggml-org/whisper.cpp) |
| 字幕對齊 | 中文語音時間錨點 · [Silero VAD](https://github.com/snakers4/silero-vad) · [Aeneas](https://github.com/readbeyond/aeneas) 備援 |
| 網頁介面 | React · TypeScript |
| 後端服務 | FastAPI |

Docker 建置時會核對模型的 SHA-256。缺少可用中文語音時間錨點時，會退回 Aeneas 並顯示提醒。

目前開發以網頁版為主：[網頁介面](web/frontend) ｜ [後端](web/backend) ｜ [對齊核心](core) ｜ [測試](tests) ｜ [開發指引](web/README.md)
