"""Pydantic schemas for the web-first rSubtitle API."""
from typing import List, Optional
from pydantic import BaseModel, Field


class SubtitleCue(BaseModel):
    """Single subtitle cue with millisecond precision."""
    locked: bool = False
    review: bool = False
    index: int = Field(..., ge=1)
    start_ms: int = Field(..., ge=0)
    end_ms: int = Field(..., ge=0)
    text: str


class TranscriptWord(BaseModel):
    """Single ASR word-level timestamp returned by compatible engines."""
    start_ms: int = Field(..., ge=0)
    end_ms: int = Field(..., ge=0)
    text: str


class TranscriptSegment(BaseModel):
    """Single ASR segment returned by transcription engines."""
    start_ms: int = Field(..., ge=0)
    end_ms: int = Field(..., ge=0)
    text: str
    words: List[TranscriptWord] = Field(default_factory=list)


class AsrEngineStatus(BaseModel):
    """Availability and readiness of an ASR inference backend."""
    id: str
    name: str
    available: bool
    weights_ready: bool
    recommended_model: str
    taiwanese_note: str
    detail: str


class AsrCapabilitiesResponse(BaseModel):
    """Summary of available ASR engines in the current environment."""
    any_ready: bool
    engines: List[AsrEngineStatus]


class TranscriptRecord(BaseModel):
    """Persisted transcription and alignment workspace record."""
    id: str
    title: str
    audio_sha256: str = ""
    audio_filename: str
    language: str
    engine: str
    model: str
    created_at: str
    updated_at: str
    segments: List[TranscriptSegment] = Field(default_factory=list)
    transcript_text: str = ""
    cues: List[SubtitleCue] = Field(default_factory=list)
    aligned_srt: str = ""


class TranscriptRecordUpdate(BaseModel):
    """Partial update payload for a saved workspace record."""
    title: Optional[str] = None
    language: Optional[str] = None
    transcript_text: Optional[str] = None
    cues: Optional[List[SubtitleCue]] = None
    aligned_srt: Optional[str] = None


class TranscribeResponse(BaseModel):
    """Response returned after ASR transcription completes."""
    status: str
    record: TranscriptRecord
    warnings: List[str] = Field(default_factory=list)
