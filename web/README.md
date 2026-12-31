
# 音頻對齊字幕

網頁版不需安裝桌面 App，任何瀏覽器皆可使用。網頁版僅接受上傳，不讀取本機路徑。

## 使用方式

1. 上傳音訊檔（.mp3 / .wav）
2. 上傳純文字稿（.txt），支援 UTF-8 / Big5 / GBK 編碼
3. 選擇對齊語言
4. 點擊「開始對齊」
5. 下載 .srt 字幕檔

## 技術架構

- 後端：FastAPI + [Aeneas](https://github.com/readbeyond/aeneas) 強制對齊
- 前端：React + TypeScript + Vite
- 部署：Hugging Face Spaces（Docker）
