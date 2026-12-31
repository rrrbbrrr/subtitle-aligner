export interface SubtitleCue {
  locked?: boolean;
  review?: boolean;
  index: number;
  start_ms: number;
  end_ms: number;
  text: string;
}

export interface TranscriptSegment {
  start_ms: number;
  end_ms: number;
  text: string;
}

export interface TranscriptRecord {
  id: string;
  title: string;
  audio_filename: string;
  language: string;
  engine: string;
  model: string;
  created_at: string;
  updated_at: string;
  segments: TranscriptSegment[];
  transcript_text: string;
  cues: SubtitleCue[];
  aligned_srt: string;
}

export interface AsrEngineStatus {
  id: string;
  name: string;
  available: boolean;
  weights_ready: boolean;
  recommended_model: string;
  taiwanese_note: string;
  detail: string;
}

export interface AsrCapabilities {
  any_ready: boolean;
  engines: AsrEngineStatus[];
}
