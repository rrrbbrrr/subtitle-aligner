interface AlignControlsProps {
  language: string;
  setLanguage: (lang: string) => void;
  isAligning: boolean;
  canAlign: boolean;
  onAlign: () => void;
}

export function AlignControls({
  language,
  setLanguage,
  isAligning,
  canAlign,
  onAlign,
}: AlignControlsProps) {
  return (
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
        onClick={onAlign}
        disabled={!canAlign || isAligning}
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
  );
}
