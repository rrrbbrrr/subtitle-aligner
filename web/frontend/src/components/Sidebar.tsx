import { useMemo, useState } from 'react';
import type { TranscriptRecord } from '../types/subtitle';

interface SidebarProps {
  records: TranscriptRecord[];
  activeRecordId: string | null;
  loading: boolean;
  onSelect: (record: TranscriptRecord) => void;
  onNewWorkspace: () => void;
  onDelete: (recordId: string) => void;
}

function formatDateLabel(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleString('zh-TW', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function Sidebar({
  records,
  activeRecordId,
  loading,
  onSelect,
  onNewWorkspace,
  onDelete,
}: SidebarProps) {
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return records;
    return records.filter(
      (rec) =>
        rec.title.toLowerCase().includes(q) ||
        rec.audio_filename.toLowerCase().includes(q) ||
        rec.transcript_text.toLowerCase().includes(q),
    );
  }, [records, query]);

  return (
    <aside className="sidebar" aria-label="完成紀錄側欄">
      <div className="sidebar-header">
        <div>
          <h2>完成紀錄</h2>
          <span className="sidebar-count">{records.length} 筆專案</span>
        </div>
        <button type="button" className="btn-compact" onClick={onNewWorkspace}>
          + 新工作區
        </button>
      </div>

      <div className="sidebar-search">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="搜尋檔名或台詞…"
          aria-label="搜尋完成紀錄"
        />
      </div>

      <div className="sidebar-list">
        {loading && records.length === 0 && (
          <p className="sidebar-empty">載入紀錄中…</p>
        )}
        {!loading && filtered.length === 0 && (
          <p className="sidebar-empty">
            {records.length === 0
              ? '尚無轉錄或對齊紀錄。轉錄或儲存後會顯示於此。'
              : '找不到符合條件的紀錄。'}
          </p>
        )}
        {filtered.map((rec) => {
          const isActive = rec.id === activeRecordId;
          return (
            <div
              key={rec.id}
              className={`sidebar-item ${isActive ? 'active' : ''}`}
              role="button"
              tabIndex={0}
              onClick={() => onSelect(rec)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onSelect(rec);
                }
              }}
            >
              <div className="sidebar-item-top">
                <strong className="sidebar-item-title">{rec.title || rec.audio_filename}</strong>
                <button
                  type="button"
                  className="sidebar-delete"
                  title="刪除紀錄"
                  aria-label={`刪除 ${rec.title}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    onDelete(rec.id);
                  }}
                >
                  ×
                </button>
              </div>
              <div className="sidebar-item-meta">
                <span>{rec.cues.length} 句</span>
                <span>{rec.engine === 'aeneas' ? '強制對齊' : rec.engine}</span>
                <span>{formatDateLabel(rec.updated_at)}</span>
              </div>
            </div>
          );
        })}
      </div>
    </aside>
  );
}
