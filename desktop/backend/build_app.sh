#!/bin/bash

# 1. 確保在 backend 資料夾內執行
cd "$(dirname "$0")"

# 2. 回到上一層進入 frontend 編譯 React 靜態網頁
echo "正在編譯 React 前端資源..."
cd ../frontend
npm run build

if [ $? -ne 0 ]; then
    echo "前端編譯失敗！"
    exit 1
fi

echo "前端編譯成功。開始進行後端打包..."

# 3. 回到 backend 資料夾
cd ../backend

# 4. 移除先前的打包產物
rm -rf build dist

# 5. 確保環境變數載入以啟用 python
if [ -d "venv" ]; then
    source venv/bin/activate
fi

# 6. 使用 PyInstaller 進行封裝
# --noconfirm: 覆蓋現有
# --onedir: 建立資料夾 (比單一檔案 --onefile 啟動快且穩定)
# --windowed: 不顯示系統終端機黑窗
# --add-data: 將剛剛前台的靜態資源一併封裝 (- 號在 Unix 為 : Windows 為 ;)
echo "正在使用 PyInstaller 封裝應用程式..."
pyinstaller --noconfirm --onedir --windowed \
    --name "音頻對齊字幕系統" \
    --add-data "../frontend/dist:frontend_dist" \
    --add-data "$HOME/nltk_data:nltk_data" \
    --hidden-import "torch" \
    --hidden-import "transformers" \
    --hidden-import "librosa" \
    --hidden-import "textgrid" \
    --hidden-import "parselmouth" \
    --collect-all "praatio" \
    --hidden-import "nltk" \
    --collect-all "g2p_en" \
    --collect-all "g2pM" \
    --collect-all aeneas \
    gui.py

if [ $? -eq 0 ]; then
    echo ""
    echo "🎉 打包完成！"
    echo "您的應用程式位於: aeneas-webapp/backend/dist/音頻對齊字幕系統.app"
else
    echo "打包失敗！"
    exit 1
fi
