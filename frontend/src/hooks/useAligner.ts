import { useState, useCallback } from 'react';

export interface FileInfo {
  name: string;
  path?: string;
  fileObj?: File;
}

export interface SrtBlock {
  index: string;
  time: string;
  text: string;
}

export function parseSrt(srt: string): SrtBlock[] {
  return srt
    .trim()
    .split(/\n\n+/)
    .map((block) => {
      const lines = block.trim().split('\n');
      return {
        index: lines[0] ?? '',
        time: lines[1] ?? '',
        text: lines.slice(2).join('\n'),
      };
    })
    .filter((b) => b.index && b.time);
}

export function useAligner() {
  const [audioFile, setAudioFile] = useState<FileInfo | null>(null);
  const [txtFile, setTxtFile] = useState<FileInfo | null>(null);
  const [language, setLanguage] = useState<string>('cmn');
  const [isAligning, setIsAligning] = useState<boolean>(false);
  const [resultSrt, setResultSrt] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleAlign = async () => {
    if (!audioFile || !txtFile) return;
    setIsAligning(true);
    setErrorMsg(null);
    setResultSrt(null);

    const formData = new FormData();
    if (audioFile.path) {
      formData.append('audio_path', audioFile.path);
    } else if (audioFile.fileObj) {
      formData.append('audio_file', audioFile.fileObj);
    }

    if (txtFile.path) {
      formData.append('txt_path', txtFile.path);
    } else if (txtFile.fileObj) {
      formData.append('txt_file', txtFile.fileObj);
    }
    formData.append('language', language);

    try {
      const response = await fetch('http://localhost:8000/align', {
        method: 'POST',
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        throw new Error(errorData.detail || `HTTP error! status: ${response.status}`);
      }

      const data = await response.json();
      if (data.status === 'error') {
        throw new Error(data.message || '字幕對齊失敗，請檢查日誌。');
      }
      setResultSrt(data.aligned_srt);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : '發生未知錯誤，請檢查後端日誌。';
      setErrorMsg(message);
    } finally {
      setIsAligning(false);
    }
  };

  const downloadSrt = useCallback(async () => {
    if (!resultSrt || !txtFile) return;
    try {
      if (txtFile.path) {
        const srtPath = txtFile.path.replace(/\.txt$/i, '_aligned.srt');
        const response = await fetch('http://localhost:8000/save', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ srt_content: resultSrt, absolute_path: srtPath }),
        });
        if (!response.ok) throw new Error(`HTTP error! status: ${response.status}`);
        const data = await response.json();
        if (data.status === 'success') {
          alert(`字幕檔已自動儲存至：\n${data.path}`);
        } else {
          throw new Error('儲存失敗');
        }
      } else {
        const defaultName = audioFile ? `${audioFile.name.replace(/\.[^.]+$/, '')}_aligned.srt` : 'aligned_output.srt';
        const response = await fetch('http://localhost:8000/dialog/save', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ srt_content: resultSrt, default_filename: defaultName }),
        });
        if (!response.ok) throw new Error(`HTTP error! status: ${response.status}`);
        const data = await response.json();
        if (data.status === 'success') {
          alert(`字幕檔已儲存至：\n${data.path}`);
        } else if (data.status !== 'cancelled') {
          throw new Error('儲存失敗');
        }
      }
    } catch (err: unknown) {
      console.warn('Backend save failed:', err);
      const blob = new Blob([resultSrt], { type: 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = audioFile ? `${audioFile.name.replace(/\.[^.]+$/, '')}_aligned.srt` : 'aligned_output.srt';
      a.click();
      URL.revokeObjectURL(url);
    }
  }, [resultSrt, txtFile, audioFile]);

  return {
    audioFile,
    setAudioFile,
    txtFile,
    setTxtFile,
    language,
    setLanguage,
    isAligning,
    resultSrt,
    errorMsg,
    handleAlign,
    downloadSrt
  };
}
