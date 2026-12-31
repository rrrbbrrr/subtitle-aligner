---
title: rSubtitle
emoji: 🎙️
colorFrom: blue
colorTo: indigo
sdk: docker
pinned: false
short_description: 把錄音轉成字幕，或替校訂好的逐字稿配上時間碼。邊聽邊調整，匯出 SRT。
---

# rSubtitle

**把錄音和逐字稿做成可以直接剪輯的 SRT 字幕。**

[開啟網頁版](https://rrrbbrrr-subtitle-aligner.hf.space/) · [查看 Hugging Face Space](https://huggingface.co/spaces/rrrbbrrr/subtitle-aligner) · [本機部署](#本機部署)

rSubtitle 把轉錄、對齊和校稿放在同一個瀏覽器視窗。你可以一邊聽訪談，一邊修改人名、調整斷句，直接在波形上拉動字幕的起訖時間。

## 從哪裡開始？

| 手上的素材 | 選擇模式 | 操作 |
| --- | --- | --- |
| 只有錄音 | 語音轉錄 | 匯入音訊，按「開始轉錄」，取得第一版字幕。 |
| 錄音和校訂好的文字 | 字幕對齊 | 匯入音訊，貼上文字或匯入 TXT，每行一句，再按「開始對齊」。 |

切換模式會保留編輯內容。只有按下「開始轉錄」或「開始對齊」才會送出工作。文字稿建議使用 UTF-8，換行位置就是你希望的字幕分句。

## 邊聽邊校稿

1. **找位置**　搜尋文字或字幕編號，按句子旁的 ▶ 從該句播放。空白鍵可暫停或繼續，編輯文字時仍可輸入空格。
2. **改文字**　點進右側字幕直接修改。用上方工具分割一句、合併下句或刪除多餘的句子。
3. **調時間**　拖曳色塊移動整句，拖曳左右邊緣調整單一入點或出點。拖曳兩句中間的 ↔ 可一起移動前句出點與後句入點，保留原本的停頓。也能直接輸入毫秒時間碼。
4. **保存成果**　手調過的時間會自動鎖定。按「儲存」保留校稿紀錄，按「匯出 SRT」下載字幕檔。

中文對齊會比對語音辨識結果與校訂稿，搭配人聲偵測避開停頓。遇到台語、多人搶話或長段配樂，請優先試聽「待檢查」的句子。未標記的時間也可能有誤差。

## 素材與隱私

公開網頁版會把執行轉錄或對齊所需的音訊、文字稿送到 Hugging Face Space 處理。公開部署停用伺服器共用歷史紀錄，字幕紀錄保存在目前瀏覽器。重新整理後，試聽時需重新選取原音檔。使用共用電腦請清除紀錄，重要成果請另外下載 SRT。

**未公開訪談或敏感錄音建議使用本機部署。**

## 本機部署

安裝 Docker 後，在終端機執行以下指令。首次建置需連網下載依賴、推論引擎與模型，完成後可在本機處理音訊，無需安裝或開啟 Vibe。

```sh
git clone https://github.com/rrrbbrrr/subtitle-aligner.git
cd subtitle-aligner
docker build -t rsubtitle .
docker run --rm -p 127.0.0.1:7860:7860 rsubtitle
```

開啟 [本機工作區](http://127.0.0.1:7860)。CPU 轉錄長音檔需要時間，建議先用短錄音確認流程。

## 技術與開發

- **轉錄**　[whisper.cpp](https://github.com/ggml-org/whisper.cpp) 載入 [Breeze-ASR-25](https://huggingface.co/MediaTek-Research/Breeze-ASR-25) 的 [Q5_K 權重](https://huggingface.co/kusema/breeze-asr-ggml)。Docker 建置時核對模型的 SHA-256。
- **對齊**　中文使用語音時間錨點與 [Silero VAD](https://github.com/snakers4/silero-vad)。缺少可用錨點時退回 [Aeneas](https://github.com/readbeyond/aeneas)，並顯示提醒。
- **程式結構**　[網頁介面](web/frontend) 使用 React 與 TypeScript，[後端](web/backend) 使用 FastAPI。[對齊核心](core) 與 [測試](tests) 分開維護。目前開發以網頁版為主。

[開發環境與測試指引](web/README.md)
