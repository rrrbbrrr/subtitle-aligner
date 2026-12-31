import type { SubtitleCue } from '../types/subtitle';

const TIMECODE_REGEX = /^(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})$/;

/**
 * 將毫秒轉換為標準 SRT 時間碼 (HH:MM:SS,mmm)
 */
export function formatMsToSrt(ms: number): string {
  const clamped = Math.max(0, Math.round(ms));
  const hours = Math.floor(clamped / 3_600_000);
  const remAfterHours = clamped % 3_600_000;
  const minutes = Math.floor(remAfterHours / 60_000);
  const remAfterMinutes = remAfterHours % 60_000;
  const seconds = Math.floor(remAfterMinutes / 1000);
  const millis = remAfterMinutes % 1000;

  return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')},${String(millis).padStart(3, '0')}`;
}

/**
 * 解析 SRT 時間碼字串為毫秒，格式無效時回傳 null
 */
export function parseSrtTimeToMs(value: string): number | null {
  const match = TIMECODE_REGEX.exec(value.trim());
  if (!match) return null;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  const seconds = Number(match[3]);
  const millis = Number(match[4]);
  if (minutes > 59 || seconds > 59) return null;
  return ((hours * 3600 + minutes * 60 + seconds) * 1000) + millis;
}

/**
 * 將 SRT 純文字解析為結構化字幕陣列
 */
export function parseSrtToCues(srt: string): SubtitleCue[] {
  if (!srt.trim()) return [];
  const blocks = srt.trim().split(/\r?\n\r?\n+/);
  const cues: SubtitleCue[] = [];

  for (const block of blocks) {
    const lines = block.split(/\r?\n/).map((line) => line.replace(/\r$/, ''));
    if (lines.length < 2) continue;
    const timeLine = lines[1];
    if (!timeLine || !timeLine.includes('-->')) continue;
    const [rawStart, rawEnd] = timeLine.split('-->').map((part) => part.trim());
    const startMs = parseSrtTimeToMs(rawStart);
    const endMs = parseSrtTimeToMs(rawEnd);
    if (startMs === null || endMs === null) continue;

    cues.push({
      index: cues.length + 1,
      start_ms: startMs,
      end_ms: Math.max(startMs + 50, endMs),
      text: lines.slice(2).join('\n'),
    });
  }
  return cues;
}

/**
 * 將結構化字幕陣列序列化為標準 SRT 字串
 */
export function serializeCuesToSrt(cues: SubtitleCue[]): string {
  if (cues.length === 0) return '';
  return (
    cues
      .map((cue, idx) => {
        const start = formatMsToSrt(cue.start_ms);
        const end = formatMsToSrt(cue.end_ms);
        return `${idx + 1}\n${start} --> ${end}\n${cue.text.trim()}`;
      })
      .join('\n\n') + '\n'
  );
}
