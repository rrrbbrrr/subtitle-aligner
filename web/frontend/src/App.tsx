import { useState, useCallback } from 'react';
import type { DragEvent } from 'react';

// NOTE: 網頁版 — 移除 openFileDialog（不再呼叫後端原生對話框），
// 改為直接使用 HTML input[type=file] 選檔，下載也改為純瀏覽器行為。
// API 呼叫使用相對路徑，由 Vite dev proxy 轉發至後端 :8000
const API_BASE = '';

interface SrtBlock {
  index: string;
  time: string;
  text: string;
}

function parseSrt(srt: string): SrtBlock[] {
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

function App() {
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [txtFile, setTxtFile] = useState<File | null>(null);
  const [language, setLanguage] = useState<string>('cmn');
  const [isAligning, setIsAligning] = useState<boolean>(false);
  const [resultSrt, setResultSrt] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  // ── 拖放處理 ──
  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.currentTarget.classList.add('active');
  };

  const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.currentTarget.classList.remove('active');
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>, type: 'audio' | 'txt') => {
    e.preventDefault();
    e.currentTarget.classList.remove('active');
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      const file = e.dataTransfer.files[0];
      if (type === 'audio') setAudioFile(file);
      else setTxtFile(file);
    }
  };

  // ── 點擊選檔（標準瀏覽器 input） ──
  const openFilePicker = (type: 'audio' | 'txt') => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = type === 'audio' ? 'audio/*,.mp3,.wav,.m4a,.flac' : '.txt,text/plain';
    input.onchange = () => {
      if (input.files && input.files.length > 0) {
        const file = input.files[0];
        if (type === 'audio') setAudioFile(file);
        else setTxtFile(file);
      }
    };
    input.click();
  };

  const removeFile = (type: 'audio' | 'txt', e: React.MouseEvent) => {
    e.stopPropagation();
    if (type === 'audio') setAudioFile(null);
    else setTxtFile(null);
  };

  // ── 對齊 ──
  const handleAlign = async () => {
    if (!audioFile || !txtFile) return;
    setIsAligning(true);
    setErrorMsg(null);
    setResultSrt(null);

    const formData = new FormData();
    formData.append('audio_file', audioFile);
    formData.append('txt_file', txtFile);
    formData.append('language', language);

    try {
      const response = await fetch(`${API_BASE}/api/align`, {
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

  // ── 下載（純瀏覽器，無需後端） ──
  const downloadSrt = useCallback(() => {
    if (!resultSrt) return;
    const blob = new Blob([resultSrt], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const baseName = audioFile?.name.replace(/\.[^.]+$/, '') ?? 'output';
    a.download = `${baseName}_aligned.srt`;
    a.click();
    URL.revokeObjectURL(url);
  }, [resultSrt, audioFile]);

  // ── 複製 ──
  const copySrt = useCallback(() => {
    if (!resultSrt) return;
    navigator.clipboard.writeText(resultSrt).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }, [resultSrt]);

  return (
    <div className="app-container">
      <header className="app-header">
        <h1>自動上字</h1>
        <p className="app-subtitle">快速、準確的語音自動對齊工具</p>
      </header>

      <div className="glass-panel">
        <div className="upload-grid">
          {/* 音訊上傳區 */}
          <div
            className={`dropzone ${audioFile ? 'has-file' : ''}`}
            onClick={() => openFilePicker('audio')}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={(e) => { e.stopPropagation(); handleDrop(e, 'audio'); }}
          >
            {audioFile ? (
              <div className="file-info" style={{ flexDirection: 'column' }}>
                <span className="dropzone-icon">🎵</span>
                <div>{audioFile.name}</div>
                <div className="waveform-container">
                  <div className="wave-bar" /><div className="wave-bar" />
                  <div className="wave-bar" /><div className="wave-bar" />
                  <div className="wave-bar" />
                </div>
                <button className="remove-file" onClick={(e) => removeFile('audio', e)}>
                  <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
                    <path d="M9 3L3 9M3 3L9 9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                  </svg>
                </button>
              </div>
            ) : (
              <>
                <div className="dropzone-icon">🎵</div>
                <div className="dropzone-text">選擇音訊檔 (.mp3, .wav)</div>
                <div className="dropzone-hint">點擊選擇或拖放至此</div>
              </>
            )}
          </div>

          {/* 文字稿上傳區 */}
          <div
            className={`dropzone ${txtFile ? 'has-file' : ''}`}
            onClick={() => openFilePicker('txt')}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={(e) => { e.stopPropagation(); handleDrop(e, 'txt'); }}
          >
            {txtFile ? (
              <div className="file-info" style={{ flexDirection: 'column' }}>
                <span className="dropzone-icon">📝</span>
                <div>{txtFile.name}</div>
                <button className="remove-file" onClick={(e) => removeFile('txt', e)}>
                  <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
                    <path d="M9 3L3 9M3 3L9 9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                  </svg>
                </button>
              </div>
            ) : (
              <>
                <div className="dropzone-icon">📝</div>
                <div className="dropzone-text">選擇純文字稿 (.txt)</div>
                <div className="dropzone-hint">點擊選擇或拖放至此</div>
              </>
            )}
          </div>
        </div>

        {/* 語言選單 + 對齊按鈕 */}
        <div className="controls">
          <div className="input-group">
            <label htmlFor="language">對齊語言</label>
            <select
              id="language"
              className="form-select"
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
            >
              <option value="cmn">中文 (Mandarin)</option>
              <option value="eng">英文 (English)</option>
              <option value="jpn">日文 (Japanese)</option>
              <option value="kor">韓文 (Korean)</option>
              <option value="spa">西班牙文 (Spanish)</option>
              <option value="fra">法文 (French)</option>
              <option value="deu">德文 (German)</option>
            </select>
          </div>

          <button
            className="btn-primary"
            onClick={handleAlign}
            disabled={!audioFile || !txtFile || isAligning}
          >
            {isAligning ? (
              <>
                <div className="spinner" />
                <span>處理中...</span>
              </>
            ) : (
              '開始對齊'
            )}
          </button>
        </div>

        {/* 錯誤訊息 */}
        {errorMsg && (
          <div className="error-message">{errorMsg}</div>
        )}

        {/* 對齊結果 */}
        {resultSrt && (
          <div className="result-area">
            <div className="result-header">
              <h3>
                對齊結果{' '}
                <span className="srt-count">{parseSrt(resultSrt).length} 段</span>
              </h3>
              <div className="result-actions">
                <button className="btn-icon" onClick={copySrt} title="複製全部">
                  {copied ? (
                    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
                      <path d="M2 8L5.5 11.5L13 4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  ) : (
                    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
                      <rect x="4" y="4" width="9" height="9" rx="1.5" stroke="currentColor" strokeWidth="1.4" />
                      <path d="M11 4V3C11 2.44772 10.5523 2 10 2H3C2.44772 2 2 2.44772 2 3V10C2 10.5523 2.44772 11 3 11H4" stroke="currentColor" strokeWidth="1.4" />
                    </svg>
                  )}
                  {copied ? '已複製' : '複製'}
                </button>
                <button className="btn-secondary" onClick={downloadSrt}>
                  <svg width="14" height="14" viewBox="0 0 14 14" fill="none" style={{ marginRight: 6 }}>
                    <path d="M7 1v8M4 6l3 3 3-3M2 11h10" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                  下載 .srt
                </button>
              </div>
            </div>
            <div className="srt-preview-list">
              {parseSrt(resultSrt).map((block, i) => (
                <div key={i} className="srt-card">
                  <div className="srt-card-meta">
                    <span className="srt-index">{block.index}</span>
                    <span className="srt-time">{block.time}</span>
                  </div>
                  <div className="srt-card-text">{block.text}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default App;
