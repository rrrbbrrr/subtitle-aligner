
# 音頻對齊字幕

網頁版不需安裝桌面 App，任何瀏覽器皆可使用。網頁版僅接受上傳，不讀取本機路徑。

## 使用方式

1. 上傳音訊檔（.mp3 / .wav）
2. 上傳純文字稿（.txt），支援 UTF-8 / Big5 / GBK 編碼
3. 選擇對齊語言
4. 點擊「開始對齊」
5. 下載 .srt 字幕檔

## 部署

Space 使用根目錄 Dockerfile，在建置時下載指定版本的 Breeze INT8 模型並驗證權重。執行時由 faster-whisper 在 CPU 辨識，不需開啟 Vibe。中文對齊使用 ASR 錨點與 Silero VAD，必要時退回 Aeneas。請人工校對時間碼。

公開容器固定啟用 RSUBTITLE_PUBLIC_DEPLOYMENT=1，停用共用紀錄 API。瀏覽器保留字幕紀錄，重新整理後須重新選取音檔。上傳內容送至伺服器處理，請勿上傳敏感資料。
