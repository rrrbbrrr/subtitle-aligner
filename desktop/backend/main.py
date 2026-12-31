import os
import sys
import tempfile
import json
import logging

# Ensure GUI apps can find brew command line tools
if "/opt/homebrew/bin" not in os.environ.get("PATH", ""):
    os.environ["PATH"] = f"/opt/homebrew/bin:/usr/local/bin:{os.environ.get('PATH', '')}"

# NOTE: 寫入 log 到 /tmp 方便在打包環境中偵錯
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.StreamHandler(sys.stderr),
        logging.FileHandler("/tmp/aeneas_app_debug.log", mode="w", encoding="utf-8"),
    ]
)

# Add Charsiu to Python Path so we can import it dynamically
base_path = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))

# Ensure NLTK finds the packaged data
import nltk
nltk_data_path = os.path.join(base_path, "nltk_data")
if os.path.exists(nltk_data_path):
    nltk.data.path.append(nltk_data_path)

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Query
from typing import Optional
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import webview
import threading

# Global reference to pywebview window
native_window = None

from core.aligner import align
from core.vad import NoSpeech

app = FastAPI(
    title="Audio Subtitle Alignment API (Aeneas)",
    description="Automated forced alignment of audio and text.",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def read_root():
    return {"status": "ok", "message": "Alignment service is running. Supports Aeneas."}

@app.get("/dialog/open")
def open_file_dialog(file_type: str = Query("audio")):
    """
    Triggers native OS file open dialog using pywebview.
    """
    global native_window
    if native_window is None:
        if len(webview.windows) > 0:
            native_window = webview.windows[0]
        else:
            raise HTTPException(status_code=500, detail="原生視窗尚未準備好。")

    if file_type == "audio":
        file_types = ('Audio Files (*.mp3;*.wav;*.m4a;*.flac)', 'All files (*.*)')
        title = "選擇音檔"
    elif file_type == "txt":
        file_types = ('Text Files (*.txt)', 'All files (*.*)')
        title = "選擇純文字稿"
    else:
        raise HTTPException(status_code=400, detail="不支援的檔案類型")

    # This blocks until user selects a file or cancels
    result = native_window.create_file_dialog(
        webview.OPEN_DIALOG,
        allow_multiple=False,
        file_types=file_types,
        dialog_title=title
    )
    
    if result and len(result) > 0:
        file_path = result[0]
        return {"status": "success", "path": file_path, "name": os.path.basename(file_path)}
    else:
        return {"status": "cancelled"}

class SaveDialogRequest(BaseModel):
    srt_content: str
    default_filename: str = "aligned_output.srt"

@app.post("/dialog/save")
def save_file_dialog(req: SaveDialogRequest):
    """
    Triggers native OS file save dialog using pywebview.
    """
    global native_window
    if native_window is None:
        if len(webview.windows) > 0:
            native_window = webview.windows[0]
        else:
            raise HTTPException(status_code=500, detail="原生視窗尚未準備好。")
            
    # Pywebview's save dialog requires a main thread invoke or similar,
    # but since this API runs in a separate thread, `create_file_dialog` blocks
    # and might freeze if not careful. Assuming thread loop handles it in webview.
    result = native_window.create_file_dialog(
        webview.SAVE_DIALOG,
        save_filename=req.default_filename
    )

    if result and isinstance(result, str):
        save_path = result
    elif result and isinstance(result, (list, tuple)) and len(result) > 0:
        save_path = result[0]
    else:
        return {"status": "cancelled"}
        
    try:
        with open(save_path, "w", encoding="utf-8-sig") as f:
            f.write(req.srt_content)
        return {"status": "success", "path": save_path}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"儲存失敗: {str(e)}")

@app.post("/align")
async def align_subtitles(
    audio_path: Optional[str] = Form(None),
    txt_path: Optional[str] = Form(None),
    audio_file: Optional[UploadFile] = File(None),
    txt_file: Optional[UploadFile] = File(None),
    language: str = Form("cmn")
):
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            # Handle audio file
            actual_audio_path = audio_path
            if not actual_audio_path or not os.path.exists(actual_audio_path):
                if audio_file:
                    audio_ext = os.path.splitext(audio_file.filename)[1] or ".mp3"
                    actual_audio_path = os.path.join(temp_dir, f"audio{audio_ext}")
                    with open(actual_audio_path, "wb") as f:
                        f.write(await audio_file.read())
                else:
                    raise HTTPException(status_code=400, detail="未提供有效的音訊來源。")
                    
            # Handle txt file
            actual_txt_path = txt_path
            if not actual_txt_path or not os.path.exists(actual_txt_path):
                if txt_file:
                    actual_txt_path = os.path.join(temp_dir, "input.txt")
                    with open(actual_txt_path, "wb") as f:
                        f.write(await txt_file.read())
                else:
                    raise HTTPException(status_code=400, detail="未提供有效的文字稿來源。")

            with open(actual_txt_path, "rb") as f:
                raw_text = f.read()

            srt = align(actual_audio_path, raw_text, language)
            return JSONResponse(content={"status": "success", "aligned_srt": srt})

    except NoSpeech as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise  # NOTE: 直接往上拋，避免雙重包裝
    except Exception as e:
        print(f"Alignment Error: {e}")
        raise HTTPException(status_code=500, detail=f"字幕對齊失敗: {str(e)}")


class SaveSrtRequest(BaseModel):
    srt_content: str
    absolute_path: str

@app.post("/save")
def save_srt_to_absolute_path(req: SaveSrtRequest):
    try:
        # 確保目標目錄存在
        os.makedirs(os.path.dirname(req.absolute_path), exist_ok=True)

        with open(req.absolute_path, "w", encoding="utf-8-sig") as f:
            f.write(req.srt_content)
        
        return {"status": "success", "path": req.absolute_path}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"儲存檔案失敗: {str(e)}")
