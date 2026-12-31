from pathlib import Path
from tempfile import TemporaryDirectory

from aeneas.executetask import ExecuteTask
from aeneas.task import Task


def decode_transcript(raw: bytes) -> str:
    """Preserve the original decoder precedence for ambiguous byte sequences."""
    for encoding in ("utf-8", "utf-8-sig", "big5", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def align(audio_path: str, transcript: bytes, language: str) -> str:
    with TemporaryDirectory() as directory:
        source = Path(directory) / "input_fixed.txt"
        output = Path(directory) / "output.srt"
        source.write_text(decode_transcript(transcript), encoding="utf-8")
        task = Task(config_string=(
            f"task_language={language}|os_task_file_format=srt|is_text_type=plain"
        ))
        task.audio_file_path_absolute = audio_path
        task.text_file_path_absolute = str(source)
        task.sync_map_file_path_absolute = str(output)
        ExecuteTask(task).execute()
        task.output_sync_map_file()
        if not output.exists():
            raise FileNotFoundError("Aeneas output file was not found.")
        return output.read_text(encoding="utf-8")
