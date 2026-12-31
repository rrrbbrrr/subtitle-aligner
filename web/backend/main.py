import os
import sys
import tempfile
import logging

# NOTE: 網頁版後端 — 移除 pywebview 依賴，僅保留 FastAPI + Aeneas 核心邏輯
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.StreamHandler(sys.stderr),
    ]
)

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel
from typing import Optional

# Aeneas imports
from aeneas.executetask import ExecuteTask
from aeneas.task import Task

app = FastAPI(
    title="自動上字 API",
    description="Aeneas 強制對齊服務，供瀏覽器直接使用。",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "message": "Alignment service is running."}


@app.post("/api/align")
async def align_subtitles(
    audio_file: UploadFile = File(...),
    txt_file: UploadFile = File(...),
    language: str = Form("cmn")
):
    """
    接收音訊檔與純文字稿，透過 Aeneas 進行強制對齊，回傳 SRT 字串。
    網頁版只接受 File blob（不接受絕對路徑），簡化後端邏輯。
    """
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            # 儲存音訊檔到暫存目錄
            audio_ext = os.path.splitext(audio_file.filename or "audio.mp3")[1] or ".mp3"
            actual_audio_path = os.path.join(temp_dir, f"audio{audio_ext}")
            with open(actual_audio_path, "wb") as f:
                f.write(await audio_file.read())

            # 儲存文字稿到暫存目錄
            raw_text = await txt_file.read()

            # NOTE: 自動偵測編碼，支援繁中常見的 Big5 / GBK
            decoded_text = None
            for encoding in ['utf-8', 'utf-8-sig', 'big5', 'gbk']:
                try:
                    decoded_text = raw_text.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
            if not decoded_text:
                decoded_text = raw_text.decode('utf-8', errors='ignore')

            txt_in_path = os.path.join(temp_dir, "input_fixed.txt")
            with open(txt_in_path, "w", encoding="utf-8") as f:
                f.write(decoded_text)

            srt_out_path = os.path.join(temp_dir, "output.srt")

            # 執行 Aeneas 強制對齊
            logging.info(f"Starting Aeneas alignment — language={language}")
            config_string = f"task_language={language}|os_task_file_format=srt|is_text_type=plain"

            task = Task(config_string=config_string)
            task.audio_file_path_absolute = actual_audio_path
            task.text_file_path_absolute = txt_in_path
            task.sync_map_file_path_absolute = srt_out_path

            ExecuteTask(task).execute()
            task.output_sync_map_file()

            if os.path.exists(srt_out_path):
                with open(srt_out_path, "r", encoding="utf-8") as f:
                    aligned_srt_content = f.read()

                return JSONResponse(content={
                    "status": "success",
                    "aligned_srt": aligned_srt_content
                })
            else:
                raise Exception("Aeneas output file was not found.")

    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"Alignment Error: {e}")
        raise HTTPException(status_code=500, detail=f"字幕對齊失敗: {str(e)}")


# NOTE: 在生產環境（Docker/HF Spaces）中，FastAPI 直接 serve 前端 build 產出
# WORKDIR=/app，main.py 在 /app/backend/，所以 .. 往上一層到 /app/frontend/dist
frontend_dist = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend", "dist")

@app.get("/")
async def read_index():
    if os.path.exists(os.path.join(frontend_dist, "index.html")):
        return FileResponse(os.path.join(frontend_dist, "index.html"))
    return {"message": "Frontend not built yet."}

if os.path.exists(frontend_dist):
    logging.info(f"Serving frontend from: {frontend_dist}")
    # static 仍然掛載以處理 /assets 等路徑
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="static")
