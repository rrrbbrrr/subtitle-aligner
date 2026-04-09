import { useState, useCallback } from 'react';
import { parseSrt } from '../hooks/useAligner';

interface ResultPanelProps {
  resultSrt: string;
  onDownload: () => void;
}

export function ResultPanel({ resultSrt, onDownload }: ResultPanelProps) {
  const [copied, setCopied] = useState(false);

  const copySrt = useCallback(() => {
    navigator.clipboard.writeText(resultSrt).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }, [resultSrt]);

  const blocks = parseSrt(resultSrt);

  return (
    <div className="result-area">
      <div className="result-header">
        <h3>
          對齊結果 <span className="srt-count">{blocks.length} 段</span>
        </h3>
        <div className="result-actions">
          <button className="btn-icon" onClick={copySrt} title="複製全部">
            {copied ? (
              <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
                <path
                  d="M2 8L5.5 11.5L13 4"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            ) : (
              <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
                <rect x="4" y="4" width="9" height="9" rx="1.5" stroke="currentColor" strokeWidth="1.4" />
                <path
                  d="M11 4V3C11 2.44772 10.5523 2 10 2H3C2.44772 2 2 2.44772 2 3V10C2 10.5523 2.44772 11 3 11H4"
                  stroke="currentColor"
                  strokeWidth="1.4"
                />
              </svg>
            )}
            {copied ? '已複製' : '複製'}
          </button>
          <button className="btn-secondary" onClick={onDownload}>
            <svg
              width="14"
              height="14"
              viewBox="0 0 14 14"
              fill="none"
              style={{ marginRight: 6 }}
            >
              <path
                d="M7 1v8M4 6l3 3 3-3M2 11h10"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            下載 .srt
          </button>
        </div>
      </div>
      <div className="srt-timeline">
        {blocks.map((block, i) => {
          const [start, end] = block.time.split(' --> ');
          return (
            <div key={i} className="timeline-item">
              <div className="timeline-marker">
                <div className="timeline-dot" />
                {i !== blocks.length - 1 && <div className="timeline-line" />}
              </div>
              <div className="timeline-content srt-card">
                <div className="srt-card-meta">
                  <span className="srt-index">#{block.index}</span>
                  <div className="srt-time-range">
                    <span className="srt-time">{start}</span>
                    <span className="srt-time-sep">-</span>
                    <span className="srt-time">{end}</span>
                  </div>
                </div>
                <div className="srt-card-text">{block.text}</div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
