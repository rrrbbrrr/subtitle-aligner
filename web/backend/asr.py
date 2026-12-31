"""Web-applicable ASR capability evaluation and inference adapters."""
import atexit
import tempfile
from collections import deque
import importlib.util
import json
import logging
import mimetypes
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave

from web.backend.schemas import AsrCapabilitiesResponse, AsrEngineStatus, TranscriptSegment, TranscriptWord

logger = logging.getLogger(__name__)

DEFAULT_BREEZE_MODEL = "MediaTek-Research/Breeze-ASR-25"
DEFAULT_WHISPER_MODEL = "medium"
DEFAULT_BUILTIN_MODEL_FILENAME = "breeze-asr-q5_k.bin"

_ISO639_3_TO_1 = {
    "cmn": "zh",
    "eng": "en",
    "jpn": "ja",
    "kor": "ko",
    "spa": "es",
    "fra": "fr",
    "deu": "de",
}


def _to_iso639_1(language: str) -> str:
    """將專案使用的 ISO 639-3 語言代碼對應為 Whisper / Vibe / Breeze 使用的 ISO 639-1 代碼。"""
    cleaned = (language or "").strip().lower()
    return _ISO639_3_TO_1.get(cleaned, cleaned or "zh")


def _is_loopback_host(hostname: Optional[str]) -> bool:
    return (hostname or "").strip().lower() in {"127.0.0.1", "localhost", "::1"}


def _safe_exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False


def _get_default_engine_bin() -> Path:
    """回傳 rSubtitle 獨立內建引擎執行檔的預設位置（不依賴原 Vibe App 或其設定）。"""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "rSubtitle" / "engine" / "vibe-server"
    xdg_data = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    candidate = xdg_data / "rSubtitle" / "engine" / "vibe-server"
    if _safe_exists(candidate):
        return candidate
    docker_candidate = Path("/app/engine/vibe-server")
    if _safe_exists(docker_candidate):
        return docker_candidate
    return candidate


def _get_default_model_path() -> Path:
    """回傳 rSubtitle 獨立 Breeze 模型權重的預設位置（不依賴原 Vibe App 或其設定）。"""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "rSubtitle" / "engine" / DEFAULT_BUILTIN_MODEL_FILENAME
    xdg_data = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    candidate = xdg_data / "rSubtitle" / "engine" / DEFAULT_BUILTIN_MODEL_FILENAME
    if _safe_exists(candidate):
        return candidate
    docker_candidate = Path("/app/engine") / DEFAULT_BUILTIN_MODEL_FILENAME
    if _safe_exists(docker_candidate):
        return docker_candidate
    return candidate


def resolve_builtin_engine_paths() -> tuple[Optional[Path], Optional[Path]]:
    """
    解析 rSubtitle 內建引擎執行檔與模型權重路徑。
    若明確設定 RSUBTITLE_ENGINE_BIN / RSUBTITLE_MODEL_PATH（含空字串）則優先採用，否則使用 rSubtitle 獨立預設路徑。
    """
    raw_bin = os.environ.get("RSUBTITLE_ENGINE_BIN")
    if raw_bin is not None:
        bin_path = Path(raw_bin.strip()).expanduser() if raw_bin.strip() else None
    else:
        bin_path = _get_default_engine_bin()

    raw_model = os.environ.get("RSUBTITLE_MODEL_PATH")
    if raw_model is not None:
        model_path = Path(raw_model.strip()).expanduser() if raw_model.strip() else None
    else:
        model_path = _get_default_model_path()

    return bin_path, model_path


def _check_builtin_engine_files() -> tuple[bool, bool, Optional[Path], Optional[Path]]:
    """檢查內建引擎執行檔是否可執行，以及本機 ggml 模型權重檔是否存在且非空。"""
    bin_path, model_path = resolve_builtin_engine_paths()
    try:
        bin_ready = bool(bin_path and bin_path.is_file() and os.access(bin_path, os.X_OK))
    except OSError:
        bin_ready = False
    try:
        model_ready = bool(model_path and model_path.is_file() and model_path.stat().st_size > 0)
    except OSError:
        model_ready = False
    return bin_ready, model_ready, bin_path, model_path


class BuiltinEngineManager:
    """管理 rSubtitle 專屬的內部 loopback vibe-server 子程序生命週期。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._process: Optional[subprocess.Popen[str]] = None
        self._port: Optional[int] = None
        self._bin_path: Optional[Path] = None
        self._model_path: Optional[Path] = None
        self._stderr_tail: deque[str] = deque(maxlen=50)

    def is_running(self) -> bool:
        """檢查內部引擎子程序是否仍在執行且已取得連接埠。"""
        with self._lock:
            return (
                self._process is not None
                and self._process.poll() is None
                and self._port is not None
            )

    @staticmethod
    def _terminate_process(proc: subprocess.Popen[str]) -> None:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    pass
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass

    @staticmethod
    def _drain_stream(stream: object, sink: Optional[deque[str]]) -> None:
        try:
            for line in iter(stream.readline, ""):  # type: ignore[attr-defined]
                if sink is not None:
                    stripped = line.rstrip("\r\n")
                    if stripped:
                        sink.append(stripped)
        except (OSError, ValueError):
            pass

    @staticmethod
    def _read_stdout_to_queue(stream: object, out_queue: queue.Queue[Optional[str]]) -> None:
        """持續讀取 stdout 直到 EOF，避免子程序寫入緩衝區滿載而阻塞。"""
        try:
            for line in iter(stream.readline, ""):  # type: ignore[attr-defined]
                out_queue.put(line)
        except (OSError, ValueError):
            pass
        finally:
            out_queue.put(None)

    def ensure_started(self, timeout: float = 60.0) -> int:
        """啟動或複用內部 loopback ASR 子程序，並從 stdout ready JSON 取得實際 port。"""
        with self._lock:
            bin_ready, model_ready, bin_path, model_path = _check_builtin_engine_files()
            if not bin_ready or bin_path is None:
                raise AsrUnavailableError("找不到可執行的 rSubtitle 內建引擎（RSUBTITLE_ENGINE_BIN）。")
            if not model_ready or model_path is None:
                raise AsrUnavailableError("找不到 rSubtitle 內建 Breeze 模型權重（RSUBTITLE_MODEL_PATH）。")

            if (
                self.is_running()
                and self._bin_path == bin_path
                and self._model_path == model_path
                and self._port is not None
            ):
                return self._port

            self.stop()
            self._stderr_tail.clear()

            cmd = [str(bin_path), "serve", "--host", "127.0.0.1", "--port", "0", str(model_path)]
            logger.info("Starting built-in loopback ASR engine on 127.0.0.1:0")
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                )
            except OSError as exc:
                raise AsrUnavailableError(f"無法啟動內建 ASR 引擎：{exc}") from exc

            if proc.stderr is not None:
                threading.Thread(
                    target=self._drain_stream,
                    args=(proc.stderr, self._stderr_tail),
                    daemon=True,
                ).start()

            stdout_queue: queue.Queue[Optional[str]] = queue.Queue()
            if proc.stdout is not None:
                threading.Thread(
                    target=self._read_stdout_to_queue,
                    args=(proc.stdout, stdout_queue),
                    daemon=True,
                ).start()
            else:
                self._terminate_process(proc)
                raise AsrUnavailableError("內建 ASR 引擎未提供 stdout 管線。")

            deadline = time.monotonic() + max(0.5, timeout)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._terminate_process(proc)
                    raise AsrUnavailableError("內建 ASR 引擎啟動逾時，未收到 ready 訊號。")
                try:
                    line = stdout_queue.get(timeout=remaining)
                except queue.Empty:
                    self._terminate_process(proc)
                    raise AsrUnavailableError("內建 ASR 引擎啟動逾時，未收到 ready 訊號。")

                if line is None:
                    exit_code = proc.poll()
                    err_tail = " | ".join(list(self._stderr_tail)[-5:])
                    self._terminate_process(proc)
                    detail = f"（{err_tail}）" if err_tail else ""
                    raise AsrUnavailableError(
                        f"內建 ASR 引擎啟動失敗並提前結束（exit={exit_code}）{detail}"
                    )

                stripped = line.strip()
                if not stripped.startswith("{"):
                    continue
                try:
                    payload = json.loads(stripped)
                except json.JSONDecodeError:
                    continue
                if (
                    isinstance(payload, dict)
                    and payload.get("status") == "ready"
                    and isinstance(payload.get("port"), int)
                    and payload["port"] > 0
                ):
                    self._process = proc
                    self._port = payload["port"]
                    self._bin_path = bin_path
                    self._model_path = model_path
                    # 背景持續排空後續 stdout，避免長期運作時 pipe 阻塞
                    threading.Thread(
                        target=lambda q=stdout_queue: [None for _ in iter(q.get, None)],
                        daemon=True,
                    ).start()
                    logger.info("Built-in loopback ASR engine ready on 127.0.0.1:%s", self._port)
                    return self._port

    def stop(self) -> None:
        """停止內部 loopback ASR 子程序，確保關閉 rSubtitle 時不殘留程序。"""
        with self._lock:
            proc = self._process
            self._process = None
            self._port = None
            self._bin_path = None
            self._model_path = None
            if proc is not None:
                logger.info("Stopping built-in loopback ASR engine")
                self._terminate_process(proc)


builtin_engine = BuiltinEngineManager()
atexit.register(builtin_engine.stop)


def _probe_external_api(api_url: str) -> tuple[bool, bool, str, str]:
    """
    透過實際 /ready 端點檢查外部 Vibe / Breeze ASR 服務是否就緒。
    回傳 (available, weights_ready, display_name, detail)，且絕不在 detail 中暴露實際 URL。
    """
    default_name = "外部 Vibe / Breeze / OpenAI 相容 ASR 端點"
    if not api_url:
        return False, False, default_name, "未設定 ASR_API_URL 環境變數"

    parsed = urllib.parse.urlparse(api_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False, False, default_name, "外部 ASR 端點設定無效（須為 http:// 或 https:// URL）"

    custom_name = os.getenv("ASR_API_NAME", "").strip()
    display_name = custom_name or (
        "本機 Vibe / Breeze ASR 服務" if _is_loopback_host(parsed.hostname) else default_name
    )

    ready_url = os.getenv("ASR_API_READY_URL", "").strip() or f"{parsed.scheme}://{parsed.netloc}/ready"
    req = urllib.request.Request(ready_url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            status_code = getattr(resp, "status", 200)
            body = resp.read().decode("utf-8", errors="ignore").strip()
            if status_code != 200:
                return True, False, display_name, f"服務尚未就緒（/ready 回傳 HTTP {status_code}）"
            if body.startswith("{"):
                try:
                    data = json.loads(body)
                    if isinstance(data, dict) and data.get("ready") is False:
                        return True, False, display_name, "服務尚未就緒（/ready 回報未完成載入）"
                except json.JSONDecodeError:
                    pass
            return True, True, display_name, "已就緒（/ready 檢查通過）"
    except urllib.error.HTTPError as exc:
        return True, False, display_name, f"服務尚未就緒（/ready 回傳 HTTP {exc.code}）"
    except (urllib.error.URLError, TimeoutError, OSError):
        return False, False, display_name, "無法連線至外部 ASR 端點（請確認服務是否已啟動）"


def _has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _hf_cache_has_model(repo_id: str) -> bool:
    """Check local HuggingFace hub cache without making any network request."""
    hf_home = Path(os.getenv("HF_HOME", Path.home() / ".cache" / "huggingface"))
    hub_dir = hf_home / "hub"
    if not hub_dir.is_dir():
        return False
    slug = f"models--{repo_id.replace('/', '--')}"
    model_dir = hub_dir / slug
    return model_dir.is_dir() and any(model_dir.rglob("*.safetensors")) or any(model_dir.rglob("*.bin"))


def _whisper_cache_has_any() -> bool:
    """Check if faster-whisper / CTranslate2 or HuggingFace Whisper weights exist locally."""
    hf_home = Path(os.getenv("HF_HOME", Path.home() / ".cache" / "huggingface"))
    hub_dir = hf_home / "hub"
    if hub_dir.is_dir():
        for entry in hub_dir.iterdir():
            if "whisper" in entry.name.lower() and entry.is_dir():
                return True
    custom_dir = os.getenv("WHISPER_MODEL_DIR", "")
    if custom_dir and Path(custom_dir).is_dir():
        return True
    return False


def get_asr_capabilities() -> AsrCapabilitiesResponse:
    """
    Inspect installed Python packages, local model weights, and external Vibe/Whisper API env vars.
    Never downloads weights or fakes availability.
    """
    api_url = os.getenv("ASR_API_URL", "").strip()
    bin_ready, model_ready, bin_path, model_path = _check_builtin_engine_files()
    builtin_ready = bin_ready and model_ready
    has_faster_whisper = _has_module("faster_whisper")
    has_transformers = _has_module("transformers") and _has_module("torch")
    has_mlx_whisper = _has_module("mlx_whisper")

    breeze_ready = has_transformers and _hf_cache_has_model(DEFAULT_BREEZE_MODEL)
    faster_ready = has_faster_whisper and _whisper_cache_has_any()
    mlx_ready = has_mlx_whisper and _whisper_cache_has_any()
    ext_available, ext_ready, ext_name, ext_detail = _probe_external_api(api_url)

    cli = bool(bin_path and bin_path.name == "whisper-cli")
    if builtin_ready and cli:
        builtin_detail = "已就緒（Breeze Q5_K · whisper.cpp CPU）"
    elif builtin_ready:
        builtin_detail = (
            "已就緒（內建引擎已於本機 loopback 運行）"
            if builtin_engine.is_running()
            else "已就緒（已備妥獨立引擎與本機 Breeze 權重，轉錄時自動於 loopback 啟動）"
        )
    elif bin_ready:
        builtin_detail = "已找到獨立引擎執行檔，但缺少本機 Breeze 模型權重（RSUBTITLE_MODEL_PATH）"
    elif model_ready:
        builtin_detail = "已找到本機 Breeze 模型權重，但缺少獨立引擎執行檔（RSUBTITLE_ENGINE_BIN）"
    else:
        builtin_detail = "尚未配置獨立引擎執行檔或本機 Breeze 權重（可設定 RSUBTITLE_ENGINE_BIN 與 RSUBTITLE_MODEL_PATH）"

    engines: List[AsrEngineStatus] = [
        AsrEngineStatus(
            id="builtin-breeze",
            name="Breeze Q5_K (whisper.cpp)" if cli else "內建 Breeze ASR (vibe-server)",
            available=bin_ready,
            weights_ready=builtin_ready,
            recommended_model=model_path.name if model_path else DEFAULT_BUILTIN_MODEL_FILENAME,
            taiwanese_note="rSubtitle 獨立內建轉錄引擎（支援國語與台語混合採訪），不依賴外部 Vibe App。",
            detail=builtin_detail,
        ),
        AsrEngineStatus(
            id="breeze-asr",
            name="Breeze-ASR-25 (Transformers)",
            available=has_transformers,
            weights_ready=breeze_ready,
            recommended_model=DEFAULT_BREEZE_MODEL,
            taiwanese_note="支援國語與台語混合採訪，推薦用於台灣口音與國台語夾雜。",
            detail=(
                "已就緒（偵測到 transformers/torch 與本機權重）"
                if breeze_ready
                else (
                    "已安裝套件但缺少本機權重（MediaTek-Research/Breeze-ASR-25）"
                    if has_transformers
                    else "未安裝 transformers / torch，且無本機模型權重"
                )
            ),
        ),
        AsrEngineStatus(
            id="faster-whisper",
            name="Whisper (faster-whisper / CTranslate2)",
            available=has_faster_whisper,
            weights_ready=faster_ready,
            recommended_model=DEFAULT_WHISPER_MODEL,
            taiwanese_note="適合 Docker / CPU / GPU 網頁部署；純台語易被轉成國語近音字，建議搭配校稿。",
            detail=(
                "已就緒（偵測到 faster-whisper 與本機快取權重）"
                if faster_ready
                else (
                    "已安裝 faster-whisper，但本機尚無快取權重"
                    if has_faster_whisper
                    else "未安裝 faster-whisper（離線環境缺少 ctranslate2>=4.0 套件）"
                )
            ),
        ),
        AsrEngineStatus(
            id="mlx-whisper",
            name="MLX Whisper (Apple Silicon)",
            available=has_mlx_whisper,
            weights_ready=mlx_ready,
            recommended_model="mlx-community/whisper-large-v3-turbo",
            taiwanese_note="僅限 Apple Silicon 本機加速，不適用於 Linux Docker / HF Spaces。",
            detail=(
                "已就緒（偵測到 mlx-whisper 與本機權重）"
                if mlx_ready
                else (
                    "已安裝 mlx-whisper，但本機尚無快取權重"
                    if has_mlx_whisper
                    else "未安裝 mlx-whisper"
                )
            ),
        ),
        AsrEngineStatus(
            id="external-api",
            name=ext_name,
            available=ext_available,
            weights_ready=ext_ready,
            recommended_model=os.getenv("ASR_API_MODEL", "whisper-1"),
            taiwanese_note="可連接本機 Vibe / Breeze 服務或自架 Whisper/Breeze API（由伺服器端環境變數設定）。",
            detail=ext_detail,
        ),
    ]

    any_ready = any(e.available and e.weights_ready for e in engines)
    return AsrCapabilitiesResponse(any_ready=any_ready, engines=engines)


class AsrUnavailableError(RuntimeError):
    """Raised when the requested ASR engine or its model weights are missing."""


def _run_faster_whisper(audio_path: str, language: str, model_name: str) -> List[TranscriptSegment]:
    from faster_whisper import WhisperModel  # type: ignore

    whisper_lang = _to_iso639_1(language)
    local_only = os.getenv("ASR_OFFLINE_ONLY", "1") == "1"
    model = WhisperModel(model_name or DEFAULT_WHISPER_MODEL, device="auto", compute_type="auto", local_files_only=local_only)
    segments_iter, _ = model.transcribe(audio_path, language=whisper_lang, vad_filter=True, word_timestamps=True)
    return [
        TranscriptSegment(
            start_ms=max(0, round(seg.start * 1000)),
            end_ms=max(0, round(seg.end * 1000)),
            words=[TranscriptWord(start_ms=round(w.start * 1000), end_ms=round(w.end * 1000),
                                  text=w.word) for w in seg.words or []],
            text=seg.text.strip(),
        )
        for seg in segments_iter
        if seg.text.strip()
    ]


def _run_breeze_asr(audio_path: str, language: str, model_name: str) -> List[TranscriptSegment]:
    from transformers import pipeline  # type: ignore

    model_id = model_name or DEFAULT_BREEZE_MODEL
    local_only = os.getenv("ASR_OFFLINE_ONLY", "1") == "1"
    asr = pipeline(
        "automatic-speech-recognition",
        model=model_id,
        chunk_length_s=30,
        return_timestamps=True,
        model_kwargs={"local_files_only": local_only},
    )
    out = asr(audio_path)
    chunks = out.get("chunks") or []
    results: List[TranscriptSegment] = []
    for chunk in chunks:
        ts = chunk.get("timestamp") or (0.0, 0.0)
        start_s = float(ts[0] or 0.0)
        end_s = float(ts[1] if ts[1] is not None else start_s + 1.0)
        text = str(chunk.get("text", "")).strip()
        if text:
            results.append(
                TranscriptSegment(
                    start_ms=max(0, round(start_s * 1000)),
                    end_ms=max(0, round(end_s * 1000)),
                    text=text,
                )
            )
    if not results and out.get("text", "").strip():
        results.append(TranscriptSegment(start_ms=0, end_ms=1000, text=str(out["text"]).strip()))
    return results


def _post_openai_transcription(
    api_url: str,
    audio_path: str,
    language: str,
    model_name: str,
    error_label: str,
    word_timestamps: bool = False,
) -> List[TranscriptSegment]:
    """以 OpenAI 相容 multipart/form-data 格式呼叫轉錄端點並解析 verbose_json segments。"""
    boundary = f"----rsubtitle-{uuid.uuid4().hex}"
    filename = Path(audio_path).name
    mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    audio_bytes = Path(audio_path).read_bytes()

    parts: List[bytes] = []
    api_lang = _to_iso639_1(language)
    form_fields = [
        ("model", model_name or "whisper-1"),
        ("response_format", "verbose_json"),
        ("language", api_lang),
    ]
    if word_timestamps:
        # 明確向內建 Breeze / OpenAI 相容端點請求詞級時間戳記
        form_fields.append(("word_timestamps", "true"))
    for name, value in form_fields:
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8")
        )
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
        f"Content-Type: {mime}\r\n\r\n".encode("utf-8")
    )
    parts.append(audio_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)

    req = urllib.request.Request(
        api_url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        logger.warning("%s HTTP error: status=%s", error_label, exc.code)
        raise AsrUnavailableError(f"{error_label}回應錯誤（HTTP {exc.code}）") from exc
    except urllib.error.URLError as exc:
        logger.warning("%s connection error: %s", error_label, exc.reason)
        raise AsrUnavailableError(f"{error_label}連線失敗，請確認服務是否啟動且就緒。") from exc

    segments = payload.get("segments") or []
    if segments:
        parsed_segments: List[TranscriptSegment] = []
        for s in segments:
            seg_text = str(s.get("text", "")).strip()
            if not seg_text:
                continue
            raw_words = s.get("words") or []
            parsed_words = [
                TranscriptWord(
                    start_ms=max(0, round(float(w.get("start", 0)) * 1000)),
                    end_ms=max(0, round(float(w.get("end", 0)) * 1000)),
                    text=str(w.get("word", w.get("text", ""))).strip(),
                )
                for w in raw_words
                if str(w.get("word", w.get("text", ""))).strip()
            ]
            parsed_segments.append(
                TranscriptSegment(
                    start_ms=max(0, round(float(s.get("start", 0)) * 1000)),
                    end_ms=max(0, round(float(s.get("end", 0)) * 1000)),
                    text=seg_text,
                    words=parsed_words,
                )
            )
        return parsed_segments
    text = str(payload.get("text", "")).strip()
    return [TranscriptSegment(start_ms=0, end_ms=1000, text=text)] if text else []


def _run_whisper_cli(binary: Path, model: Path, audio: str, language: str) -> List[TranscriptSegment]:
    """Read millisecond offsets from whisper.cpp. Keep each request isolated."""
    with tempfile.TemporaryDirectory() as root:
        wav = os.path.join(root, "input.wav")
        output = Path(root) / "result"
        _decode_to_16k_mono_wav(audio, wav)
        proc = subprocess.run(
            [str(binary), "-ng", "-t", "2", "-m", str(model), "-f", wav,
             "-l", _to_iso639_1(language), "-ojf", "-of", str(output)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            timeout=7200,
        )
        result = output.with_suffix(".json")
        if proc.returncode or not result.exists():
            raise AsrUnavailableError("Breeze Q5_K 轉錄未完成，請檢查音訊格式或稍後重試。")
        payload = json.loads(result.read_text(encoding="utf-8", errors="replace"))

    segments = []
    for item in payload["transcription"]:
        text = item["text"].strip()
        start, end = item["offsets"]["from"], item["offsets"]["to"]
        if not text or end <= start:
            continue
        words = []
        for token in item.get("tokens", []):
            stamp = token.get("offsets")
            part = token["text"].strip()
            if stamp and part and not part.startswith("[_") and start <= stamp["from"] < stamp["to"] <= end:
                words.append(TranscriptWord(text=part, start_ms=stamp["from"], end_ms=stamp["to"]))
        segments.append(TranscriptSegment(text=text, start_ms=start, end_ms=end, words=words))
    return segments


def _run_builtin_breeze(audio_path: str, language: str, model_name: str) -> List[TranscriptSegment]:
    """透過 rSubtitle 自管的內部 loopback vibe-server 執行 Breeze 語音轉錄。"""
    binary, model = resolve_builtin_engine_paths()
    if binary and binary.name == "whisper-cli" and model:
        return _run_whisper_cli(binary, model, audio_path, language)
    port = builtin_engine.ensure_started()
    api_url = f"http://127.0.0.1:{port}/v1/audio/transcriptions"
    return _post_openai_transcription(
        api_url=api_url,
        audio_path=audio_path,
        language=language,
        model_name=model_name or DEFAULT_BUILTIN_MODEL_FILENAME,
        error_label="內建 Breeze ASR 引擎",
        word_timestamps=True,
    )


def _run_external_api(audio_path: str, language: str, model_name: str) -> List[TranscriptSegment]:
    api_url = os.getenv("ASR_API_URL", "").strip()
    if not api_url:
        raise AsrUnavailableError("未設定 ASR_API_URL，無法呼叫外部轉錄服務。")
    return _post_openai_transcription(
        api_url=api_url,
        audio_path=audio_path,
        language=language,
        model_name=model_name or "whisper-1",
        error_label="外部 ASR 服務",
    )


_RUNNERS: Dict[str, Callable[[str, str, str], List[TranscriptSegment]]] = {
    "builtin-breeze": _run_builtin_breeze,
    "faster-whisper": _run_faster_whisper,
    "breeze-asr": _run_breeze_asr,
    "external-api": _run_external_api,
}


def transcribe_audio(
    audio_path: str,
    language: str = "cmn",
    engine: Optional[str] = None,
    model_name: Optional[str] = None,
) -> tuple[str, str, List[TranscriptSegment], List[str]]:
    """
    Transcribe an audio file using an available ASR engine.
    Raises AsrUnavailableError with an honest message when packages or weights are missing.
    """
    caps = get_asr_capabilities()
    warnings: List[str] = []

    selected = engine
    if not selected or selected == "auto":
        ready = [e for e in caps.engines if e.available and e.weights_ready]
        if not ready:
            raise AsrUnavailableError(
                "目前環境尚未安裝可用的 ASR 推論套件或模型權重（請先安裝 faster-whisper / Breeze-ASR-25 並備妥離線權重，或設定 ASR_API_URL；您仍可直接匯入校訂逐字稿進行強制對齊）。"
            )
        selected = ready[0].id

    status = next((e for e in caps.engines if e.id == selected), None)
    if not status:
        raise AsrUnavailableError(f"不支援的 ASR 引擎: {selected}")
    if not status.available or not status.weights_ready:
        raise AsrUnavailableError(f"{status.name} 尚未就緒：{status.detail}")

    runner = _RUNNERS.get(selected)
    if not runner:
        raise AsrUnavailableError(f"尚未實作 {selected} 的網頁推論轉接器")

    if os.getenv("RSUBTITLE_PUBLIC_DEPLOYMENT") == "1":
        model_name = None
    chosen_model = model_name or status.recommended_model
    logger.info("Running ASR transcription with engine=%s model=%s language=%s", selected, chosen_model, language)
    segments = runner(audio_path, language, chosen_model)
    if language == "cmn" and selected == "faster-whisper":
        warnings.append("提醒：一般 Whisper 對台語或國台語夾雜可能出現近音錯字，建議於逐字稿區校對後再執行強制對齊。")
    return selected, chosen_model, segments, warnings


def _decode_to_16k_mono_wav(audio_path: str, out_wav_path: str) -> None:
    """使用 ffmpeg 一次將來源音訊解碼為 16kHz 單聲道 16-bit PCM WAV，供短窗切分使用。"""
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-y",
        "-loglevel",
        "error",
        "-i",
        audio_path,
        "-map",
        "0:a:0",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        out_wav_path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        detail = (proc.stderr or "").strip()
        raise RuntimeError(f"ffmpeg 16k 單聲道解碼失敗：{detail or proc.returncode}")


def transcribe_audio_windows(
    audio_path: str,
    windows: Sequence[Tuple[int, int]],
    language: str = "cmn",
    engine: Optional[str] = None,
    model_name: Optional[str] = None,
    pad_ms: int = 500,
) -> Tuple[List[Optional[List[TranscriptSegment]]], List[str]]:
    """
    對指定的時間視窗列表 [(start_ms, end_ms), ...] 進行短窗重轉錄。
    僅執行一次 ffmpeg 解碼至 16k mono WAV，切分視窗時加上上下文 padding 並精確還原全局毫秒 offset。
    若單一視窗重轉錄失敗，該視窗回傳 None 並附加警示，不中斷其餘視窗。
    """
    if not windows:
        return [], []

    import tempfile

    results: List[Optional[List[TranscriptSegment]]] = []
    warnings: List[str] = []

    with tempfile.TemporaryDirectory() as tmp_dir:
        mono_wav = os.path.join(tmp_dir, "decoded_16k.wav")
        _decode_to_16k_mono_wav(audio_path, mono_wav)

        with wave.open(mono_wav, "rb") as wf:
            sample_rate = wf.getframerate()
            sampwidth = wf.getsampwidth()
            channels = wf.getnchannels()
            total_frames = wf.getnframes()
            total_ms = round(total_frames * 1000 / max(1, sample_rate))

            for idx, (win_start_ms, win_end_ms) in enumerate(windows):
                slice_start_ms = max(0, win_start_ms - max(0, pad_ms))
                slice_end_ms = min(total_ms, win_end_ms + max(0, pad_ms))
                if slice_end_ms <= slice_start_ms:
                    results.append([])
                    continue

                start_frame = min(total_frames, max(0, int(slice_start_ms * sample_rate // 1000)))
                end_frame = min(total_frames, max(start_frame + 1, int(slice_end_ms * sample_rate // 1000)))
                wf.setpos(start_frame)
                pcm_bytes = wf.readframes(end_frame - start_frame)

                win_wav = os.path.join(tmp_dir, f"win_{idx}.wav")
                with wave.open(win_wav, "wb") as out_wf:
                    out_wf.setnchannels(channels)
                    out_wf.setsampwidth(sampwidth)
                    out_wf.setframerate(sample_rate)
                    out_wf.writeframes(pcm_bytes)

                try:
                    _, _, win_segs, win_warnings = transcribe_audio(
                        win_wav,
                        language=language,
                        engine=engine,
                        model_name=model_name,
                    )
                    for w in win_warnings:
                        if w not in warnings:
                            warnings.append(w)

                    shifted: List[TranscriptSegment] = []
                    for seg in win_segs:
                        g_start = slice_start_ms + seg.start_ms
                        g_end = slice_start_ms + seg.end_ms
                        mid = 0.5 * (g_start + g_end)
                        # 僅保留中心點落於目標視窗範圍內的片段，避免 padding 邊緣重複錯配
                        if mid < win_start_ms or mid >= win_end_ms or g_end <= g_start:
                            continue
                        clamped_start = max(win_start_ms, g_start)
                        clamped_end = min(win_end_ms, max(clamped_start + 1, g_end))
                        shifted_words = [
                            TranscriptWord(
                                start_ms=max(win_start_ms, slice_start_ms + w.start_ms),
                                end_ms=min(win_end_ms, max(win_start_ms + 1, slice_start_ms + w.end_ms)),
                                text=w.text,
                            )
                            for w in seg.words
                            if (slice_start_ms + 0.5 * (w.start_ms + w.end_ms)) >= win_start_ms
                            and (slice_start_ms + 0.5 * (w.start_ms + w.end_ms)) < win_end_ms
                        ]
                        shifted.append(
                            TranscriptSegment(
                                start_ms=clamped_start,
                                end_ms=clamped_end,
                                text=seg.text,
                                words=shifted_words,
                            )
                        )
                    results.append(shifted or None)
                except Exception as exc:
                    logger.warning("Window re-transcription failed for [%s, %s]: %s", win_start_ms, win_end_ms, exc)
                    warnings.append(
                        f"短窗重轉錄失敗（{win_start_ms / 1000:.1f}s–{win_end_ms / 1000:.1f}s），已保留原始 ASR 區段並標記低信心。"
                    )
                    results.append(None)

    return results, warnings
