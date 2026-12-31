import os
import sys
import threading
import time
import uvicorn
import webview
from main import app as fastapi_app

def resource_path(relative_path):
    """取得打包後的正確靜態資源絕對路徑"""
    try:
        # PyInstaller 打包後的臨時目錄會存在 sys._MEIPASS 中
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

def start_server():
    """在獨立執行緒中啟動 FastAPI"""
    # 將啟動方式改為使用 module name 或傳入 app 實例, 在 PyInstaller 中最好直接傳 app 實例
    # 但需注意 uvicorn 一些參數在 Windows 或特定環境下可能需要傳字串，若直接傳 app，某些 reload 等參數不支援
    uvicorn.run(fastapi_app, host="127.0.0.1", port=8000, log_level="error")

if __name__ == '__main__':
    # 啟動背景 FastAPI 伺服器
    server_thread = threading.Thread(target=start_server, daemon=True)
    server_thread.start()

    # 等待一秒確保伺服器上線
    time.sleep(1)

    # 推導被打包的前端靜態首頁位置
    index_html = resource_path(os.path.join("frontend_dist", "index.html"))

    if not os.path.exists(index_html):
        print(f"找不到前端檔案: {index_html}")
        # 若開發環境用，備用連線到 localhost:5173
        index_html = "http://localhost:5173"

    # 建立原生 WebView 視窗並載入前端 (可設定視窗大小)
    window = webview.create_window(
        "音頻對齊字幕系統", 
        url=f"file://{index_html}" if "http" not in index_html else index_html,
        width=1000, 
        height=800,
        resizable=True
    )
    
    # 啟動視窗 (Mac 上通常建議使用 gui='cocoa' 或系統預設)
    webview.start()
