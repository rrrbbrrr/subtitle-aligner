"""Persistent JSON store for completed transcription and alignment records."""
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import tempfile
from typing import List, Optional
import uuid

from web.backend.schemas import TranscriptRecord, TranscriptRecordUpdate

logger = logging.getLogger(__name__)


def get_records_dir() -> Path:
    """Resolve storage directory outside the git repo to avoid polluting tracked files."""
    configured = os.getenv("RSUBTITLE_DATA_DIR", "").strip()
    base = Path(configured) if configured else Path(tempfile.gettempdir()) / "rsubtitle-web-records"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _record_path(record_id: str) -> Path:
    safe_id = "".join(ch for ch in record_id if ch.isalnum() or ch in ("-", "_"))
    if not safe_id or safe_id != record_id:
        raise ValueError("Invalid record ID")
    return get_records_dir() / f"{safe_id}.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_record(
    *,
    title: str,
    audio_filename: str,
    language: str,
    engine: str,
    model: str,
    audio_sha256: str = "",
    segments: Optional[list] = None,
    transcript_text: str = "",
    cues: Optional[list] = None,
    aligned_srt: str = "",
) -> TranscriptRecord:
    """Create and atomically persist a completed workspace record."""
    now = _now_iso()
    record = TranscriptRecord(
        id=uuid.uuid4().hex[:12],
        title=title or audio_filename or "未命名專案",
        audio_filename=audio_filename,
        language=language,
        engine=engine,
        model=model,
        created_at=now,
        updated_at=now,
        audio_sha256=audio_sha256,
        segments=segments or [],
        transcript_text=transcript_text,
        cues=cues or [],
        aligned_srt=aligned_srt,
    )
    save_record(record)
    return record


def save_record(record: TranscriptRecord) -> TranscriptRecord:
    """Write a record atomically so sidebar listings never see partial JSON."""
    path = _record_path(record.id)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(record.model_dump_json(indent=2), encoding="utf-8")
    tmp_path.replace(path)
    return record


def list_records() -> List[TranscriptRecord]:
    """Return all saved records sorted newest first."""
    records_dir = get_records_dir()
    items: List[TranscriptRecord] = []
    for file in records_dir.glob("*.json"):
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            items.append(TranscriptRecord.model_validate(data))
        except Exception as exc:
            logger.warning("Skipping corrupt record file %s: %s", file.name, exc)
    items.sort(key=lambda item: item.updated_at, reverse=True)
    return items


def get_record(record_id: str) -> Optional[TranscriptRecord]:
    """Load a single record by ID, or None if missing."""
    path = _record_path(record_id)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return TranscriptRecord.model_validate(data)


def update_record(record_id: str, patch: TranscriptRecordUpdate) -> Optional[TranscriptRecord]:
    """Apply partial edits to an existing record."""
    existing = get_record(record_id)
    if existing is None:
        return None
    updates = patch.model_dump(exclude_unset=True)
    merged = {**existing.model_dump(), **updates, "updated_at": _now_iso()}
    updated = TranscriptRecord.model_validate(merged)
    return save_record(updated)


def delete_record(record_id: str) -> bool:
    """Remove a record from disk."""
    path = _record_path(record_id)
    if not path.is_file():
        return False
    path.unlink()
    return True
