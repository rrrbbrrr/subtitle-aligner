from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Dict, List, Optional, Sequence

from aeneas.executetask import ExecuteTask
from aeneas.task import Task

from core.silence import trim_edges
from core.vad import detect_pauses
from core.zh_aligner import AsrSegment, align_zh_with_asr, refine_asr_segments_with_windows, _has_reliable_word_timestamps


@dataclass
class AlignmentOutput:
    """強制對齊輸出結果與方法/警告中繼資料。"""
    aligned_srt: str
    method: str
    asr_source: Optional[str] = None
    warnings: List[str] = field(default_factory=list)
    stats: Dict[str, Any] = field(default_factory=dict)


def decode_transcript(raw: bytes) -> str:
    """Preserve the original decoder precedence for ambiguous byte sequences."""
    for encoding in ("utf-8", "utf-8-sig", "big5", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def _run_aeneas(audio_path: str, decoded_text: str, language: str, pauses: Optional[list] = None) -> str:
    """執行原始 Aeneas 強制對齊（中文時搭配 Silero VAD trim_edges）。"""
    with TemporaryDirectory() as directory:
        source = Path(directory) / "input_fixed.txt"
        output = Path(directory) / "output.srt"
        source.write_text(decoded_text, encoding="utf-8")
        task = Task(config_string=(
            f"task_language={language}|os_task_file_format=srt|is_text_type=plain"
        ))
        task.audio_file_path_absolute = audio_path
        task.text_file_path_absolute = str(source)
        task.sync_map_file_path_absolute = str(output)
        if language == "cmn" and pauses is None:
            pauses = detect_pauses(audio_path)
        ExecuteTask(task).execute()
        if language == "cmn" and pauses is not None:
            cues = [f for f in task.sync_map.leaves() if f.is_regular]
            trim_edges(cues, pauses)
        task.output_sync_map_file()
        if not output.exists():
            raise FileNotFoundError("Aeneas output file was not found.")
        return output.read_text(encoding="utf-8")


def align_with_metadata(
    audio_path: str,
    transcript: bytes,
    language: str,
    asr_segments: Optional[Sequence[AsrSegment]] = None,
    asr_source: Optional[str] = None,
    asr_warnings: Optional[Sequence[str]] = None,
    window_transcribe=None,
) -> AlignmentOutput:
    """
    執行字幕強制對齊並回傳包含對齊方法、ASR 來源、警告與統計資訊的完整結果。
    中文優先使用 ASR 時間錨點 + Silero VAD 人聲區間；無 ASR 或匹配失敗時退回 Aeneas + VAD。
    """
    decoded = decode_transcript(transcript)
    if language != "cmn":
        srt = _run_aeneas(audio_path, decoded, language)
        return AlignmentOutput(aligned_srt=srt, method="aeneas")

    pauses = detect_pauses(audio_path)
    warnings: List[str] = list(asr_warnings or [])

    if asr_segments:
        extra, uncertain = {}, []
        if window_transcribe:
            asr_segments, notes, uncertain, extra = refine_asr_segments_with_windows(
                asr_segments, pauses, window_transcribe)
            warnings.extend(notes)
            if uncertain:
                warnings.append("部分短窗辨識失敗，已保留原時間，請複核。")
        estimated = sum(not _has_reliable_word_timestamps(s) for s in asr_segments)
        extra["estimated_segments"] = estimated
        if estimated:
            warnings.append(f"{estimated}/{len(asr_segments)} 個辨識片段缺少可靠逐詞時間，已按片段估算。")
        zh_res = align_zh_with_asr(decoded.splitlines(), asr_segments, pauses, uncertain)
        if not zh_res.fallback_recommended:
            warnings.extend(zh_res.warnings)
            return AlignmentOutput(
                aligned_srt=zh_res.aligned_srt,
                method=zh_res.method,
                asr_source=asr_source,
                warnings=warnings,
                stats={
                    **extra,
                    "total_cues": len(zh_res.cues),
                    "matched_anchors": zh_res.matched_anchors,
                    "anchored_cues": zh_res.anchored_cues,
                    "low_confidence_cues": zh_res.low_confidence_cues,
                    "low_confidence_indices": zh_res.low_confidence_indices,
                    "vad_speech_regions": zh_res.vad_speech_regions,
                },
            )
        warnings.extend(zh_res.warnings)
    else:
        warnings.append(
            "目前無可用 ASR 轉錄結果，已退回 Aeneas + Silero VAD 強制對齊；長音檔或國台語夾雜片段可能出現時間偏移，建議人工校對。"
        )

    srt = _run_aeneas(audio_path, decoded, language, pauses=pauses)
    return AlignmentOutput(
        aligned_srt=srt,
        method="aeneas_vad_fallback",
        asr_source=asr_source or "none",
        warnings=warnings,
    )


def align(audio_path: str, transcript: bytes, language: str) -> str:
    """保留既有介面：回傳對齊後的 SRT 字串。"""
    return _run_aeneas(audio_path, decode_transcript(transcript), language)
