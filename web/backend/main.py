"""FastAPI web backend for rSubtitle (transcription, forced alignment, and workspace records)."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
import hashlib
import os
import re
import sys
import tempfile
from typing import List, Optional
import uuid

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.StreamHandler(sys.stderr)],
)
logger = logging.getLogger(__name__)

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from core.aligner import align_with_metadata, decode_transcript
from core.vad import NoSpeech
from core.zh_aligner import AsrSegment, AsrWord
from web.backend.asr import (
    AsrUnavailableError,
    _check_builtin_engine_files,
    builtin_engine,
    get_asr_capabilities,
    transcribe_audio, transcribe_audio_windows,
)
from web.backend.records import (
    create_record,
    delete_record,
    get_record,
    list_records,
    update_record,
)
from web.backend.schemas import (
    AsrCapabilitiesResponse,
    SubtitleCue,
    TranscribeResponse,
    TranscriptRecord,
    TranscriptRecordUpdate,
)

@asynccontextmanager
async def lifespan(_app: FastAPI):
    """管理 rSubtitle 內建 loopback ASR 引擎生命週期，關閉時確保停止 child process。"""
    if os.getenv("RSUBTITLE_AUTO_START_ENGINE", "1").strip() != "0":
        bin_ready, model_ready, binary, _ = _check_builtin_engine_files()
        if bin_ready and model_ready and binary and binary.name != "whisper-cli":
            try:
                builtin_engine.ensure_started()
            except Exception as exc:
                logger.warning("Built-in ASR engine failed to pre-start: %s", exc)
    try:
        yield
    finally:
        builtin_engine.stop()


app = FastAPI(
    title="rSubtitle 網頁版 API",
    description="語音轉錄、Aeneas + Silero VAD 強制對齊與字幕校對工作區服務。",
    version="2.1.1",
    lifespan=lifespan,
)

_DEFAULT_CORS_ORIGINS = [
    "http://127.0.0.1:7860",
    "http://localhost:7860",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]
_cors_env = os.getenv("RSUBTITLE_CORS_ORIGINS", "").strip()
_allowed_origins = (
    [origin.strip() for origin in _cors_env.split(",") if origin.strip()]
    if _cors_env
    else _DEFAULT_CORS_ORIGINS
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _is_loopback_records_allowed(request: Request) -> bool:
    """
    安全預設：僅允許本機 loopback 開發環境使用未驗證的伺服器端共用紀錄。
    只要偵測到 HF Space、公開部署旗標、反向代理標頭或非 loopback 來源，一律拒絕共用儲存。
    """
    if os.getenv("SPACE_ID", "").strip() or os.getenv("RSUBTITLE_PUBLIC_DEPLOYMENT", "").strip() == "1":
        return False
    if request.headers.get("x-forwarded-for") or request.headers.get("forwarded") or request.headers.get("x-real-ip"):
        return False

    host_header = (request.headers.get("host") or "").strip().lower()
    if host_header.startswith("["):
        hostname = host_header.split("]")[0].lstrip("[")
    else:
        hostname = host_header.split(":")[0]
    if hostname not in {"127.0.0.1", "localhost", "::1", "testserver"}:
        return False

    client_host = request.client.host if request.client else ""
    return client_host in {"127.0.0.1", "::1", "testclient"}


def _require_records_access(request: Request) -> None:
    """阻擋非本機或公開環境存取未驗證的 /api/records API，防止跨使用者資料揭露。"""
    if not _is_loopback_records_allowed(request):
        raise HTTPException(
            status_code=403,
            detail="公開環境停用共用紀錄，請使用瀏覽器本機紀錄。",
        )

_SRT_TIME_RE = re.compile(r"^(\d{2}):(\d{2}):(\d{2})[,.](\d{3})$")


def _srt_time_to_ms(value: str) -> int:
    match = _SRT_TIME_RE.match(value.strip())
    if not match:
        return 0
    h, m, s, ms = (int(part) for part in match.groups())
    return ((h * 3600) + (m * 60) + s) * 1000 + ms


def _ms_to_srt_time(ms: int) -> str:
    clamped = max(0, ms)
    h = clamped // 3_600_000
    rem = clamped % 3_600_000
    m = rem // 60_000
    rem %= 60_000
    s = rem // 1000
    millis = rem % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{millis:03d}"


def parse_srt_to_cues(srt: str) -> List[SubtitleCue]:
    """Parse an SRT string into structured SubtitleCue models."""
    cues: List[SubtitleCue] = []
    for block in re.split(r"\r?\n\r?\n+", srt.strip()):
        lines = [line.rstrip("\r") for line in block.splitlines()]
        if len(lines) < 2 or "-->" not in lines[1]:
            continue
        start_str, end_str = [part.strip() for part in lines[1].split("-->", 1)]
        cues.append(
            SubtitleCue(
                index=len(cues) + 1,
                start_ms=_srt_time_to_ms(start_str),
                end_ms=_srt_time_to_ms(end_str),
                text="\n".join(lines[2:]),
            )
        )
    return cues


def cues_to_srt(cues: List[SubtitleCue]) -> str:
    """Render structured cues into standard SRT format."""
    blocks = []
    for idx, cue in enumerate(cues, start=1):
        blocks.append(
            f"{idx}\n{_ms_to_srt_time(cue.start_ms)} --> {_ms_to_srt_time(cue.end_ms)}\n{cue.text.strip()}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


@app.get("/api/health")
def health_check():
    return {"status": "ok", "version": app.version, "message": "Alignment service is running."}


@app.get("/api/asr/capabilities", response_model=AsrCapabilitiesResponse)
def asr_capabilities():
    """Return honest availability of local/web ASR engines and model weights."""
    return get_asr_capabilities()


@app.post("/api/transcribe", response_model=TranscribeResponse)
async def transcribe_media(
    request: Request,
    audio_file: UploadFile = File(...),
    language: str = Form("cmn"),
    engine: str = Form("auto"),
    model_name: Optional[str] = Form(None),
):
    """
    Run ASR transcription on an uploaded audio/media file and immediately persist
    the completed record so it appears in the sidebar.
    """
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            filename = audio_file.filename or "audio.wav"
            ext = os.path.splitext(filename)[1] or ".wav"
            actual_audio_path = os.path.join(temp_dir, f"audio{ext}")
            with open(actual_audio_path, "wb") as f:
                content = await audio_file.read()
                digest = hashlib.sha256(content).hexdigest()
                f.write(content)
                del content

            used_engine, used_model, segments, warnings = transcribe_audio(
                actual_audio_path,
                language=language,
                engine=engine,
                model_name=model_name,
            )

        transcript_text = "\n".join(seg.text for seg in segments if seg.text.strip())
        cues = [
            SubtitleCue(index=i, start_ms=seg.start_ms, end_ms=seg.end_ms, text=seg.text)
            for i, seg in enumerate(segments, start=1)
        ]
        srt = cues_to_srt(cues)
        title = os.path.splitext(filename)[0] or "未命名轉錄"
        if _is_loopback_records_allowed(request):
            record = create_record(
                title=title,
                audio_filename=filename,
                audio_sha256=digest,
                language=language,
                engine=used_engine,
                model=used_model,
                segments=segments,
                transcript_text=transcript_text,
                cues=cues,
                aligned_srt=srt,
            )
        else:
            now = datetime.now(timezone.utc).isoformat()
            record = TranscriptRecord(
                id=f"ephemeral-{uuid.uuid4().hex[:12]}",
                title=title,
                audio_filename=filename,
                audio_sha256=digest,
                language=language,
                engine=used_engine,
                model=used_model,
                created_at=now,
                updated_at=now,
                segments=segments,
                transcript_text=transcript_text,
                cues=cues,
                aligned_srt=srt,
            )
            warnings.append("非本機環境已停用伺服器端共用紀錄儲存，請直接於瀏覽器校對並匯出 SRT。")
        return TranscribeResponse(status="success", record=record, warnings=warnings)
    except AsrUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Transcription Error: %s", exc)
        raise HTTPException(status_code=500, detail=f"語音轉錄失敗: {exc}") from exc


@app.get("/api/records", response_model=List[TranscriptRecord], dependencies=[Depends(_require_records_access)])
def api_list_records():
    """List completed transcription and alignment records (loopback dev only)."""
    return list_records()


@app.post("/api/records", response_model=TranscriptRecord, dependencies=[Depends(_require_records_access)])
def api_create_record(payload: TranscriptRecord):
    """Create or import a record directly from the web workspace (loopback dev only)."""
    return create_record(
        title=payload.title,
        audio_filename=payload.audio_filename,
        language=payload.language,
        engine=payload.engine,
        model=payload.model,
        segments=payload.segments,
        transcript_text=payload.transcript_text,
        cues=payload.cues,
        aligned_srt=payload.aligned_srt,
    )


@app.get("/api/records/{record_id}", response_model=TranscriptRecord, dependencies=[Depends(_require_records_access)])
def api_get_record(record_id: str):
    try:
        record = get_record(record_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="找不到該筆紀錄")
    return record


@app.patch("/api/records/{record_id}", response_model=TranscriptRecord, dependencies=[Depends(_require_records_access)])
def api_update_record(record_id: str, patch: TranscriptRecordUpdate):
    try:
        updated = update_record(record_id, patch)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="找不到該筆紀錄")
    return updated


@app.delete("/api/records/{record_id}", dependencies=[Depends(_require_records_access)])
def api_delete_record(record_id: str):
    try:
        removed = delete_record(record_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not removed:
        raise HTTPException(status_code=404, detail="找不到該筆紀錄")
    return {"status": "deleted", "id": record_id}


def _to_zh_asr_segments(segments: list) -> List[AsrSegment]:
    """將 Pydantic TranscriptSegment 列表轉換為核心對齊器使用的 AsrSegment。"""
    return [
        AsrSegment(
            start_ms=seg.start_ms,
            end_ms=seg.end_ms,
            text=seg.text,
            words=tuple(
                AsrWord(start_ms=w.start_ms, end_ms=w.end_ms, text=w.text)
                for w in getattr(seg, "words", []) or []
            ),
        )
        for seg in segments
        if seg.text.strip()
    ]


@app.post("/api/align")
async def align_subtitles(
    request: Request,
    audio_file: UploadFile = File(...),
    txt_file: Optional[UploadFile] = File(None),
    transcript_text: Optional[str] = Form(None),
    language: str = Form("cmn"),
    record_id: Optional[str] = Form(None),
):
    """
    接收音訊檔與純文字稿（檔案或文字欄位），中文優先重用轉錄紀錄或內建 ASR 時間錨點搭配 Silero VAD
    校正對齊；無可用 ASR 時退回 Aeneas + Silero VAD，並回傳方法與警告欄位。
    """
    if txt_file is None and (transcript_text is None or not transcript_text.strip()):
        raise HTTPException(status_code=422, detail="請提供 txt_file 或 transcript_text。")

    try:
        asr_segments: Optional[List[AsrSegment]] = None
        asr_source: Optional[str] = None
        asr_warnings: List[str] = []

        with tempfile.TemporaryDirectory() as temp_dir:
            audio_ext = os.path.splitext(audio_file.filename or "audio.mp3")[1] or ".mp3"
            actual_audio_path = os.path.join(temp_dir, f"audio{audio_ext}")
            with open(actual_audio_path, "wb") as f:
                content = await audio_file.read()
                digest = hashlib.sha256(content).hexdigest()
                f.write(content)
                del content

            raw_text = (
                await txt_file.read()
                if txt_file is not None
                else transcript_text.encode("utf-8")
            )

            if language == "cmn" and _is_loopback_records_allowed(request):
                candidates = [r for r in list_records() if r.audio_sha256 == digest
                              and r.language == language and r.segments]
                existing = next((r for r in candidates if r.id == record_id), None)
                if not existing and candidates:
                    existing = candidates[0]
                if existing:
                    asr_segments = _to_zh_asr_segments(existing.segments)
                    asr_source = f"record:{existing.engine}"

            if language == "cmn" and not asr_segments:
                try:
                    caps = get_asr_capabilities()
                    if caps.any_ready:
                        used_engine, _used_model, segments, transcribe_warnings = transcribe_audio(
                            actual_audio_path,
                            language=language,
                            engine="auto",
                        )
                        asr_warnings.extend(transcribe_warnings)
                        converted = _to_zh_asr_segments(segments)
                        if converted:
                            asr_segments = converted
                            asr_source = used_engine
                except Exception as exc:
                    logger.warning("Auto ASR during /api/align failed, falling back to Aeneas + VAD: %s", exc)
                    asr_warnings.append(f"自動 ASR 輔助對齊未完成（{exc}），已退回 Aeneas + Silero VAD。")

            def retry_windows(windows):
                try:
                    groups, notes = transcribe_audio_windows(
                        actual_audio_path, windows, language, engine="auto")
                    return [_to_zh_asr_segments(group) if group else None for group in groups], notes
                except Exception:
                    return [None] * len(windows), ["短窗轉錄無法執行，請檢查時間。"]

            result = align_with_metadata(
                actual_audio_path,
                raw_text,
                language,
                asr_segments=asr_segments,
                asr_source=asr_source,
                asr_warnings=asr_warnings,
                window_transcribe=retry_windows,
            )

        srt = result.aligned_srt
        # Alignment is a preview. Only an explicit save may change a record.
        return JSONResponse(
            content={
                "status": "success",
                "aligned_srt": srt,
                "method": result.method,
                "asr_source": result.asr_source,
                "warnings": result.warnings,
                "stats": result.stats,
            }
        )

    except NoSpeech as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Alignment Error: %s", e)
        raise HTTPException(status_code=500, detail=f"字幕對齊失敗: {str(e)}")


frontend_dist = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend", "dist")


@app.get("/")
async def read_index():
    if os.path.exists(os.path.join(frontend_dist, "index.html")):
        return FileResponse(os.path.join(frontend_dist, "index.html"))
    return {"message": "Frontend not built yet."}


if os.path.exists(frontend_dist):
    logger.info("Serving frontend from: %s", frontend_dist)
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="static")
