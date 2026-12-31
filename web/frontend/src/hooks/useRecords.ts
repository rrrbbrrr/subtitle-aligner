import { useCallback, useEffect, useState } from 'react';
import type { SubtitleCue, TranscriptRecord } from '../types/subtitle';

const LOCAL_RECORDS_KEY = 'rsubtitle_web_records_v1';

function readLocalRecords(): TranscriptRecord[] {
  try {
    const raw = window.localStorage.getItem(LOCAL_RECORDS_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function writeLocalRecords(records: TranscriptRecord[]) {
  try {
    window.localStorage.setItem(LOCAL_RECORDS_KEY, JSON.stringify(records));
  } catch {
    // 瀏覽器隱私模式或空間不足時忽略，仍保留記憶體狀態
  }
}

/**
 * 管理已完成的轉錄與對齊紀錄，確保結果即時同步至側欄與後端
 */
export function useRecords() {
  const [records, setRecords] = useState<TranscriptRecord[]>(() => readLocalRecords());
  const [loading, setLoading] = useState<boolean>(false);

  const refreshRecords = useCallback(async () => {
    setLoading(true);
    try {
      const response = await fetch('/api/records');
      if (!response.ok) return;
      const data: TranscriptRecord[] = await response.json();
      setRecords(data);
      writeLocalRecords(data);
    } catch {
      // 後端離線時保留本機紀錄
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshRecords();
  }, [refreshRecords]);

  const upsertLocalAndSync = useCallback((record: TranscriptRecord) => {
    setRecords((prev) => {
      const filtered = prev.filter((item) => item.id !== record.id);
      const next = [record, ...filtered];
      writeLocalRecords(next);
      return next;
    });
  }, []);

  const createOrSaveRecord = useCallback(
    async (payload: {
      id?: string | null;
      title: string;
      audio_filename: string;
      language: string;
      engine: string;
      model: string;
      transcript_text: string;
      cues: SubtitleCue[];
      aligned_srt: string;
    }): Promise<TranscriptRecord> => {
      if (payload.id) {
        const res = await fetch(`/api/records/${payload.id}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            title: payload.title,
            language: payload.language,
            transcript_text: payload.transcript_text,
            cues: payload.cues,
            aligned_srt: payload.aligned_srt,
          }),
        });
        if (res.ok) {
          const updated: TranscriptRecord = await res.json();
          upsertLocalAndSync(updated);
          return updated;
        }
      }

      const now = new Date().toISOString();
      const body: TranscriptRecord = {
        id: payload.id || `local-${Date.now()}`,
        title: payload.title || '未命名專案',
        audio_filename: payload.audio_filename,
        language: payload.language,
        engine: payload.engine,
        model: payload.model,
        created_at: now,
        updated_at: now,
        segments: [],
        transcript_text: payload.transcript_text,
        cues: payload.cues,
        aligned_srt: payload.aligned_srt,
      };

      const res = await fetch('/api/records', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (res.ok) {
        const created: TranscriptRecord = await res.json();
        upsertLocalAndSync(created);
        return created;
      }

      upsertLocalAndSync(body);
      return body;
    },
    [upsertLocalAndSync],
  );

  const removeRecord = useCallback(async (recordId: string) => {
    try {
      await fetch(`/api/records/${recordId}`, { method: 'DELETE' });
    } catch {
      // 忽略網路失敗，仍移除本機狀態
    }
    setRecords((prev) => {
      const next = prev.filter((item) => item.id !== recordId);
      writeLocalRecords(next);
      return next;
    });
  }, []);

  return {
    records,
    loading,
    refreshRecords,
    upsertLocalAndSync,
    createOrSaveRecord,
    removeRecord,
  };
}
