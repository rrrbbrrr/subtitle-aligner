import type { DragEvent } from 'react';
import { FileInfo } from '../hooks/useAligner';

interface FileUploadZoneProps {
  type: 'audio' | 'txt';
  file: FileInfo | null;
  onFileSet: (file: FileInfo | null) => void;
}

export function FileUploadZone({ type, file, onFileSet }: FileUploadZoneProps) {
  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.currentTarget.classList.add('active');
  };

  const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.currentTarget.classList.remove('active');
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.currentTarget.classList.remove('active');
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      const droppedFile = e.dataTransfer.files[0];
      onFileSet({ name: droppedFile.name, fileObj: droppedFile });
    }
  };

  const openFileDialog = async () => {
    try {
      const response = await fetch(`http://localhost:8000/dialog/open?file_type=${type}`);
      const data = await response.json();
      if (data.status === 'success') {
        onFileSet({ name: data.name, path: data.path });
      }
    } catch (err) {
      console.error("Failed to open file dialog", err);
      // Fallback for non-webview dev environment
      const input = document.createElement('input');
      input.type = 'file';
      input.accept = type === 'audio' ? 'audio/*' : '.txt';
      input.onchange = (e: any) => {
        if (e.target.files && e.target.files.length > 0) {
          const selectedFile = e.target.files[0];
          onFileSet({ name: selectedFile.name, fileObj: selectedFile });
        }
      };
      input.click();
    }
  };

  const removeFile = (e: React.MouseEvent) => {
    e.stopPropagation();
    onFileSet(null);
  };

  const isAudio = type === 'audio';

  return (
    <div
      className={`dropzone ${file ? 'has-file' : ''}`}
      onClick={openFileDialog}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={(e) => {
        e.stopPropagation();
        handleDrop(e);
      }}
    >
      {file ? (
        <div className="file-info" style={{ flexDirection: 'column' }}>
          <span className="dropzone-icon">{isAudio ? '🎵' : '📝'}</span>
          <div>{file.name}</div>
          {isAudio && (
            <div className="waveform-container">
              <div className="wave-bar" /><div className="wave-bar" />
              <div className="wave-bar" /><div className="wave-bar" />
              <div className="wave-bar" />
            </div>
          )}
          <button className="remove-file" onClick={removeFile}>
            <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
              <path d="M9 3L3 9M3 3L9 9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
            </svg>
          </button>
        </div>
      ) : (
        <>
          <div className="dropzone-icon">{isAudio ? '🎵' : '📝'}</div>
          <div className="dropzone-text">
            {isAudio ? '選擇音訊檔 (.mp3, .wav)' : '選擇純文字稿 (.txt)'}
          </div>
          <div className="dropzone-hint">點擊瀏覽檔案</div>
        </>
      )}
    </div>
  );
}
