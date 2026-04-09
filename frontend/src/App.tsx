import { useAligner } from './hooks/useAligner';
import { FileUploadZone } from './components/FileUploadZone';
import { AlignControls } from './components/AlignControls';
import { ResultPanel } from './components/ResultPanel';
import './index.css';

function App() {
  const {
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
    downloadSrt,
  } = useAligner();

  return (
    <div className="app-container">
      {/* Background ambient gradient */}
      <div className="ambient-background" />

      <header className="app-header">
        <h1 className="hero-title">音頻對齊字幕</h1>
        <p className="hero-subtitle">
          快速、準確的高質感語音自動對齊工具
        </p>
      </header>

      <div className="glass-panel">
        <div className="upload-grid">
          <FileUploadZone type="audio" file={audioFile} onFileSet={setAudioFile} />
          <FileUploadZone type="txt" file={txtFile} onFileSet={setTxtFile} />
        </div>

        <AlignControls
          language={language}
          setLanguage={setLanguage}
          isAligning={isAligning}
          canAlign={!!(audioFile && txtFile)}
          onAlign={handleAlign}
        />

        {errorMsg && <div className="error-message">{errorMsg}</div>}

        {resultSrt && <ResultPanel resultSrt={resultSrt} onDownload={downloadSrt} />}
      </div>
    </div>
  );
}

export default App;
