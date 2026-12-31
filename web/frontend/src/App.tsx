import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { DragEvent } from 'react';
import { AudioTimeline } from './components/AudioTimeline';
import { CueEditor } from './components/CueEditor';
import { Sidebar } from './components/Sidebar';
import { useRecords } from './hooks/useRecords';
import type { AsrCapabilities, SubtitleCue, TranscriptRecord } from './types/subtitle';
import { formatMsToSrt, parseSrtToCues, serializeCuesToSrt } from './utils/srt';

const LANGUAGES = [
  { value: 'cmn', label: '中文 (Mandarin · 含 Silero VAD 留白)' },
  { value: 'eng', label: '英文 (English)' },
  { value: 'jpn', label: '日文 (Japanese)' },
  { value: 'kor', label: '韓文 (Korean)' },
  { value: 'spa', label: '西班牙文 (Spanish)' },
  { value: 'fra', label: '法文 (French)' },
  { value: 'deu', label: '德文 (German)' },
];

function reindexCues(cues: SubtitleCue[]): SubtitleCue[] {
  return cues.map((cue, idx) => ({ ...cue, index: idx + 1 }));
}

function App() {
  const {
    records,
    loading: recordsLoading,
    upsertLocalAndSync,
    createOrSaveRecord,
    removeRecord,
  } = useRecords();

  const [activeRecordId, setActiveRecordId] = useState<string | null>(null);
  const [title, setTitle] = useState<string>('');
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [audioName, setAudioName] = useState<string | null>(null);
  const [txtFile, setTxtFile] = useState<File | null>(null);
  const [transcriptText, setTranscriptText] = useState<string>('');
  const [language, setLanguage] = useState<string>('cmn');
  const [selectedEngine, setSelectedEngine] = useState<string>('auto');
  const [capabilities, setCapabilities] = useState<AsrCapabilities | null>(null);

  const [cues, replace] = useState<SubtitleCue[]>([]);
  const history = useRef<SubtitleCue[][]>([])
  const current = useRef(cues)
  current.current=cues
  const lastChange=useRef(0)
  const setCues=useCallback((action:React.SetStateAction<SubtitleCue[]>)=>{
    const before=current.current
    const next=typeof action==='function'?action(before):action
    if(next===before)return
    if(Array.isArray(action)||Date.now()-lastChange.current>400){
      history.current.push(before)
      if(history.current.length>80)history.current.shift()
    }
    lastChange.current=Date.now()
    current.current=next
    replace(next)
    setTranscriptText(next.map(c=>c.text).join('\n'))
  },[])
  const undo=useCallback(()=>{
    const prev=history.current.pop()
    if(prev){replace(prev);setTranscriptText(prev.map(c=>c.text).join('\n'));lastChange.current=0}
  },[])
  const [side,toggle]=useState(true)
  const [mode,setMode]=useState<"align"|"transcribe">("align")
  const [draft,showDraft]=useState(false)


  const [selectedCueIndex, setSelectedCueIndex] = useState<number | null>(null);
  const [currentTimeMs, setCurrentTimeMs] = useState<number>(0);

  const [isTranscribing, setIsTranscribing] = useState<boolean>(false);
  const [isAligning, setIsAligning] = useState<boolean>(false);
  const [isSaving, setIsSaving] = useState<boolean>(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copied, setCopied] = useState<boolean>(false);

  const attached = useRef(new Map<string, File>())
  const pendingPlay = useRef<number|null>(null)
  const audioRef = useRef<HTMLAudioElement>(null);

  useEffect(() => {
    let active = true;
    fetch('/api/asr/capabilities')
      .then((res) => (res.ok ? res.json() : null))
      .then((data: AsrCapabilities | null) => {
        if (active && data) setCapabilities(data);
      })
      .catch(() => {
        // 離線或後端尚未啟動時忽略
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    return () => {
      if (audioUrl) URL.revokeObjectURL(audioUrl);
    };
  }, [audioUrl]);

  const srtOutput = useMemo(() => serializeCuesToSrt(cues), [cues]);

  const loadAudioFile = useCallback((file: File) => {
    if(audioName&&file.name!==audioName){
      setActiveRecordId(null)
      setTitle(file.name.replace(/\.[^.]+$/, ''))
    }
    if(activeRecordId&&audioName===file.name)attached.current.set(activeRecordId,file)
    setStatusMsg("已載入音訊，可按 ▶ 試聽")
    if(!current.current.length)toggle(false)
    setAudioFile(file);
    setAudioName(file.name);
    setAudioUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return URL.createObjectURL(file);
    });
    setTitle((prev) => prev || file.name.replace(/\.[^.]+$/, ''));
    setCurrentTimeMs(0);
    setErrorMsg(null);
  }, [audioName,activeRecordId]);

  const loadTxtFile = useCallback(async (file: File) => {
    showDraft(true);setTxtFile(file);
    const bytes=await file.arrayBuffer()
    let text=''
    for(const enc of ['utf-8','big5','gbk']){
      try{text=new TextDecoder(enc,{fatal:true}).decode(bytes);break}catch{continue}
    }
    if(!text){setErrorMsg('文字稿為空或無法解碼');return}
    setTranscriptText(text);
    setErrorMsg(null);
  }, []);

  const handleSelectRecord = useCallback((record: TranscriptRecord) => {
    toggle(false);setActiveRecordId(record.id);
    setTitle(record.title);
    setAudioName(record.audio_filename || null);
    setLanguage(record.language || 'cmn');
    setTranscriptText(record.transcript_text || '');
    const loadedCues =
      record.cues.length > 0
        ? reindexCues(record.cues)
        : parseSrtToCues(record.aligned_srt || '');
    history.current=[]
    pendingPlay.current=null
    const source=attached.current.get(record.id)
    setAudioFile(source??null)
    setAudioUrl(source?URL.createObjectURL(source):null)
    setTxtFile(null);setCurrentTimeMs(0);showDraft(false)
    replace(loadedCues);
    setSelectedCueIndex(loadedCues.length > 0 ? 0 : null);
    setStatusMsg(`已載入 ${loadedCues.length} 句 · ${source?"已連結音訊":"點 ▶ 選取原音檔並試聽"} · 未鎖定時間請複核`);
    setErrorMsg(null);
  }, []);

  const handleNewWorkspace = useCallback(() => {
    pendingPlay.current=null
    setActiveRecordId(null);
    setTitle('');
    setAudioFile(null);
    setAudioName(null);
    setAudioUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return null;
    });
    setTxtFile(null);
    setTranscriptText('');
    history.current=[];replace([]);showDraft(false)
    setSelectedCueIndex(null);
    setCurrentTimeMs(0);
    setStatusMsg('已開啟新工作區');
    setErrorMsg(null);
  }, []);

  const handleDrop = (e: DragEvent<HTMLElement>, type: 'audio' | 'txt') => {
    e.preventDefault();
    e.currentTarget.classList.remove('active');
    const file = e.dataTransfer.files?.[0];
    if (!file) return;
    if (type === 'audio') {
      loadAudioFile(file);
    } else {
      void loadTxtFile(file);
    }
  };

  const openFilePicker = (type: 'audio' | 'txt', start?:number) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept =
      type === 'audio'
        ? 'audio/*,.mp3,.wav,.m4a,.flac,.ogg,.webm'
        : '.txt,text/plain';
    input.onchange = () => {
      const file = input.files?.[0];
      if (!file) return;
      if (type === 'audio') {
        if(start!==undefined&&audioName&&file.name!==audioName){
          setErrorMsg('請選取原音檔 '+audioName+'，或使用「載入音訊」更換檔案')
          return
        }
        pendingPlay.current=start??null
        loadAudioFile(file)
      }
      else void loadTxtFile(file);
    };
    input.click();
  };

  const handleTranscribe = async () => {
    if (!audioFile) return;
    setIsTranscribing(true);
    setErrorMsg(null);
    setStatusMsg('正在進行語音轉錄…');

    const formData = new FormData();
    formData.append('audio_file', audioFile);
    formData.append('language', language);
    formData.append('engine', selectedEngine);

    try {
      const response = await fetch('/api/transcribe', {
        method: 'POST',
        body: formData,
      });
      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        throw new Error(errorData.detail || `轉錄失敗 (HTTP ${response.status})`);
      }
      const data = await response.json();
      const record: TranscriptRecord = data.record;
      attached.current.set(record.id,audioFile)
      upsertLocalAndSync(record);
      toggle(false);setActiveRecordId(record.id);
      setTitle(record.title);
      setTranscriptText(record.transcript_text);
      const nextCues = reindexCues(record.cues);
      history.current=[];replace(nextCues);showDraft(false)
      setSelectedCueIndex(nextCues.length > 0 ? 0 : null);
      const warn = Array.isArray(data.warnings) && data.warnings.length > 0 ? ` · ${data.warnings[0]}` : '';
      setStatusMsg(`轉錄完成並已加入左側紀錄（${nextCues.length} 句）${warn}`);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : '語音轉錄發生未知錯誤');
      setStatusMsg(null);
    } finally {
      setIsTranscribing(false);
    }
  };

  const handleAlign = async () => {
    if (!audioFile || (!txtFile && !transcriptText.trim())) return;
    setIsAligning(true);
    setErrorMsg(null);
    setStatusMsg('正在比對逐字稿與人聲時間…');

    const formData = new FormData();
    formData.append('audio_file', audioFile);
    if (transcriptText.trim()) {
      formData.append('transcript_text', transcriptText);
    } else if (txtFile) {
      formData.append('txt_file', txtFile);
    }
    formData.append('language', language);
    if (activeRecordId) {
      formData.append('record_id', activeRecordId);
    }

    try {
      const response = await fetch('/api/align', {
        method: 'POST',
        body: formData,
      });
      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        throw new Error(errorData.detail || `對齊失敗 (HTTP ${response.status})`);
      }
      const data = await response.json();
      const alignedSrt: string = data.aligned_srt || '';
      const low:number[]=data.stats?.low_confidence_indices??[]
      const fallback=language==='cmn'&&data.method!=='asr_anchored_vad'
      const nextCues=parseSrtToCues(alignedSrt).map(c=>({...c,review:fallback||low.includes(c.index)}))
      if(!nextCues.length)throw Error('未取得有效字幕')
      cues.forEach((old,i)=>{
        if(!old.locked)return
        if(nextCues.length!==cues.length||nextCues[i].text!==old.text.trim())
          throw Error('稿件已移動或修改鎖定句。請先解除相關鎖定，原字幕已保留。')
        Object.assign(nextCues[i],old)
      })
      if(nextCues.some((c,i)=>i>0&&nextCues[i-1].end_ms>c.start_ms))
        throw Error('新時間與鎖定句衝突，已保留原字幕。')
      setCues(nextCues);showDraft(false);toggle(false)
      setSelectedCueIndex(0)
      setStatusMsg([fallback?'已退回 Aeneas，請逐句檢查':'對齊完成，請儲存',...(data.warnings||[])].join(' · '))
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : '字幕對齊發生未知錯誤');
      setStatusMsg(null);
    } finally {
      setIsAligning(false);
    }
  };

  const handleSaveEdits = async () => {
    setIsSaving(true);
    setErrorMsg(null);
    try {
      if(!cues.length||cues.some(c=>!c.text.trim()))throw Error('請補上空白字幕或刪除該句')
      const saved = await createOrSaveRecord({
        id: activeRecordId,
        title: title || audioName?.replace(/\.[^.]+$/, '') || '已校訂字幕',
        audio_filename: audioName || '',
        language,
        engine: 'manual-edit',
        model: 'web-editor',
        transcript_text: cues.map((c) => c.text.trim()).filter(Boolean).join('\n') || transcriptText,
        cues,
        aligned_srt: srtOutput,
      });
      if(audioFile)attached.current.set(saved.id,audioFile)
      setActiveRecordId(saved.id);
      setStatusMsg('已儲存校訂內容至左側紀錄');
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : '儲存紀錄失敗');
    } finally {
      setIsSaving(false);
    }
  };

  const playAt = useCallback((start:number)=>{
    const player=audioRef.current
    if(!player)return
    player.currentTime=start/1000
    setCurrentTimeMs(start)
    void player.play().catch(err=>{
      if(err.name!=='AbortError')setErrorMsg('未能自動播放，請再按 ▶ 或使用下方播放器。')
    })
  },[])

  useEffect(()=>{
    const player=audioRef.current
    if(!player||pendingPlay.current===null)return
    const ready=()=>{
      const start=pendingPlay.current
      pendingPlay.current=null
      if(start!==null)playAt(start)
    }
    if(player.readyState>=1)ready()
    else player.addEventListener('loadedmetadata',ready,{once:true})
    return ()=>player.removeEventListener('loadedmetadata',ready)
  },[audioUrl,playAt])

  const handlePlayCue = (cue: SubtitleCue) => {
    if(!audioRef.current){
      setStatusMsg('請選取原音檔 '+(audioName??'')+'，將從第 '+cue.index+' 句開始播放')
      openFilePicker('audio',cue.start_ms)
      return
    }
    playAt(cue.start_ms)
  }

  const handleUpdateCueText = useCallback((index: number, text: string) => {
    setCues((prev) =>
      prev.map((cue, idx) => (idx === index ? { ...cue, text } : cue)),
    );
  }, []);

  const handleUpdateCueTimes = useCallback((index: number, startMs: number, endMs: number) => {
    const list=current.current
    if(!list[index])return
    if(list[index].start_ms===startMs && list[index].end_ms===endMs){
      setErrorMsg(null)
      return
    }
    if(startMs<(list[index-1]?.end_ms??0)||endMs>(list[index+1]?.start_ms??Infinity)||endMs<=startMs){
      setErrorMsg('時間無效或與相鄰字幕重疊');replace([...list]);return
    }
    setErrorMsg(null)
    setCues(prev=>prev.map((c,i)=>i===index?{...c,start_ms:startMs,end_ms:endMs,locked:true,review:false}:c))
  }, []);

  const handleSplitCue = useCallback((index: number) => {
    setCues((prev) => {
      const target = prev[index];
      if (!target || target.text.length<2 || target.end_ms-target.start_ms<160) return prev;
      const midMs = Math.round((target.start_ms + target.end_ms) / 2);
      const splitPoint = Math.ceil(target.text.length / 2);
      const firstText = target.text.slice(0, splitPoint).trim() || target.text;
      const secondText = target.text.slice(splitPoint).trim() || target.text;
      const next = [
        ...prev.slice(0, index),
        { ...target, end_ms: Math.max(target.start_ms + 80, midMs), text: firstText },
        { index: target.index + 1, start_ms: midMs, end_ms: Math.max(midMs + 80, target.end_ms), text: secondText },
        ...prev.slice(index + 1),
      ];
      return reindexCues(next);
    });
  }, []);

  const handleMergeWithNext = useCallback((index: number) => {
    setCues((prev) => {
      const current = prev[index];
      const nextCue = prev[index + 1];
      if (!current || !nextCue) return prev;
      const merged: SubtitleCue = {
        index: current.index,
        start_ms: current.start_ms,
        end_ms: Math.max(current.end_ms, nextCue.end_ms),
        text: `${current.text.trim()} ${nextCue.text.trim()}`.trim(),
      };
      return reindexCues([
        ...prev.slice(0, index),
        merged,
        ...prev.slice(index + 2),
      ]);
    });
  }, []);

  const handleDeleteCue = useCallback((index: number) => {
    setCues((prev) => reindexCues(prev.filter((_, idx) => idx !== index)));
    setSelectedCueIndex(null);
  }, []);

  const downloadSrt = useCallback(() => {
    if(cues.some(c=>!c.text.trim())){setErrorMsg('請補上空白字幕或刪除該句');return}
    if (!srtOutput) return;
    const blob = new Blob(['\uFEFF', srtOutput], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const baseName = (title || audioName || 'subtitle').replace(/\.[^.]+$/, '');
    a.download = `${baseName}_aligned.srt`;
    a.click();
    URL.revokeObjectURL(url);
  }, [srtOutput, title, audioName,cues]);

  const copySrt = useCallback(() => {
    if (!srtOutput) return;
    navigator.clipboard.writeText(srtOutput).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }, [srtOutput]);

  const togglePlayback = () => {
    const player = audioRef.current
    if (!player) {
      openFilePicker('audio', currentTimeMs)
    } else if (player.paused) {
      void player.play().catch(err => {
        if (err.name !== 'AbortError') setErrorMsg('播放失敗，請重新載入音訊。')
      })
    } else {
      player.pause()
    }
  }

  const busy=isTranscribing||isAligning||isSaving
  useEffect(()=>{
    const key=(e:KeyboardEvent)=>{
      if(busy)return
      if(cues.length&&(e.metaKey||e.ctrlKey)&&e.key==='s'){e.preventDefault();void handleSaveEdits()}
      if (e.defaultPrevented || e.isComposing) return
      if (e.target instanceof HTMLElement &&
          (e.target.isContentEditable || e.target.closest('textarea,select,input:not([type=range]),summary,[role=button]'))) return
      if((e.metaKey||e.ctrlKey)&&e.key==='z'){e.preventDefault();undo()}
      if (e.code === 'Space' && !e.metaKey && !e.ctrlKey && !e.altKey && !e.shiftKey) {
        e.preventDefault()
        if (!e.repeat) togglePlayback()
      }
    }
    window.addEventListener('keydown',key)
    return ()=>window.removeEventListener('keydown',key)
  })
  const lineCount = transcriptText.split('\n').filter((line) => line.trim()).length;
  const readyEngines = useMemo(
    () => capabilities?.engines.filter((eng) => eng.available && eng.weights_ready) ?? [],
    [capabilities],
  );

  const live = cues.findIndex(c => currentTimeMs >= c.start_ms && currentTimeMs < c.end_ms)
  const focus = live >= 0 && !audioRef.current?.paused ? live : selectedCueIndex ?? 0
  const cue = cues[focus]
  const jump = (i:number) => {
    if (!cues[i]) return
    setSelectedCueIndex(i)
    handlePlayCue(cues[i])
  }
  const modes = <div className="modes" role="group" aria-label="工作模式">
    <button aria-pressed={mode==='transcribe'} onClick={()=>setMode('transcribe')}>語音轉錄</button>
    <button aria-pressed={mode==='align'} onClick={()=>setMode('align')}>字幕對齊</button>
    {mode==='align'&&<>
      <button onClick={()=>openFilePicker('txt')} onDragOver={e=>e.preventDefault()} onDrop={e=>handleDrop(e,'txt')}>匯入 TXT</button>
      {!!cues.length&&<button onClick={()=>showDraft(!draft)}>{draft?'回到字幕':'逐字稿'} · {lineCount}</button>}
    </>}
  </div>
  const editing = cues.length>0 && !(mode==='align'&&draft)
  return (
    <div className="studio">
      <header>
        <div className="imports">
          <strong><b>字</b> rSubtitle</strong>
          <button title="切換歷史紀錄" onClick={()=>toggle(!side)} aria-expanded={side}>{side?'← 返回':'歷史'}</button>
          <button onClick={()=>openFilePicker('audio')} onDragOver={e=>e.preventDefault()} onDrop={e=>handleDrop(e,'audio')}>↥ 匯入音訊</button>
        </div>
        <input aria-label="專案名稱" placeholder="未命名專案" value={title} onChange={e=>setTitle(e.target.value)}/>
        <div className="actions">
          <details><summary title="設定" aria-label="設定">⚙</summary><div>
              語言<select value={language} onChange={e=>setLanguage(e.target.value)}>{LANGUAGES.map(l=><option key={l.value} value={l.value}>{l.label}</option>)}</select>
              引擎<select value={selectedEngine} onChange={e=>setSelectedEngine(e.target.value)}><option value="auto">自動選擇</option>{readyEngines.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select>
            </div></details>
          {mode==='transcribe'
            ? <button disabled={!audioFile||busy} onClick={handleTranscribe}>開始轉錄</button>
            : <button disabled={!audioFile||!transcriptText.trim()||busy} onClick={handleAlign}>開始對齊</button>}
          <button className="primary" disabled={!cues.length} onClick={downloadSrt}>↧ 匯出 SRT</button>
        </div>
      </header>
      <div className="work">
        <main>
          <div className="desk">
        {side&&<>      <Sidebar
        records={records}
        activeRecordId={activeRecordId}
        loading={recordsLoading}
        onSelect={handleSelectRecord}
        onNewWorkspace={handleNewWorkspace}
        onDelete={(id) => {
          attached.current.delete(id)
          void removeRecord(id);
          if (activeRecordId === id) setActiveRecordId(null);
        }}
      /></>}
          {!side&&<section className="monitor" aria-label="字幕預覽">
            {cue ? <>
              <div className="monitor-top"><span>字幕預覽</span><span>{focus+1} / {cues.length}</span></div>
              <div className="context">
                <button disabled={!focus} onClick={()=>jump(focus-1)}>{cues[focus-1]?.text}</button>
                <div className="caption">{cue.text}</div>
                <button disabled={!cues[focus+1]} onClick={()=>jump(focus+1)}>{cues[focus+1]?.text}</button>
              </div>
              <div className="transport">
                <small>{formatMsToSrt(cue.start_ms)} – {formatMsToSrt(cue.end_ms)}</small>
                <div>
                  <button disabled={!focus} onClick={()=>jump(focus-1)}>上一句</button>
                  <button onClick={()=>jump(focus)}>▶ 重聽</button>
                  <button disabled={!cues[focus+1]} onClick={()=>jump(focus+1)}>下一句</button>
                </div>
              </div>
            </> : <button className="drop" onClick={()=>openFilePicker('audio')}
              onDragOver={e=>e.preventDefault()} onDrop={e=>handleDrop(e,'audio')}>
              <span>＋</span>{audioName||'拖入音訊或點此選取'}
            </button>}
          </section>}
          <button className="rail" onClick={()=>toggle(!side)} title="切換歷史與預覽">{side?'‹ 字幕預覽':'› 歷史紀錄'}</button>
          <section className="editor">
          {!editing&&modes}
          {(errorMsg||statusMsg)&&<div role="status" className={errorMsg?'warn':''}>{errorMsg||statusMsg}</div>}
          {mode==='transcribe'&&!cues.length?<div className="draft">
            <h2>語音轉錄</h2>
            <p>載入音訊，按「開始轉錄」產生字幕。轉錄完成後可直接校稿。</p>
          </div>:(mode==='align'&&draft)||!cues.length?<div className="draft">
            <h2>{cues.length?'校訂逐字稿':'開始製作字幕'}</h2>
            <p>載入音訊並貼上逐字稿，每行一句，再按「開始對齊」。</p>
            <textarea value={transcriptText} placeholder="在這裡貼上逐字稿…" onChange={e=>setTranscriptText(e.target.value)}/>
          </div>:<>
          <CueEditor modes={modes} onUnlock={i=>replace(prev=>prev.map((c,j)=>j===i?{...c,locked:false}:c))}
            cues={cues}
            selectedCueIndex={selectedCueIndex}
            currentTimeMs={currentTimeMs}
            onSelectCue={setSelectedCueIndex}
            onPlayCue={handlePlayCue}
            onUpdateCueText={handleUpdateCueText}
            onUpdateCueTimes={handleUpdateCueTimes}
            onSplitCue={handleSplitCue}
            onMergeWithNext={handleMergeWithNext}
            onDeleteCue={handleDeleteCue}
          />
</>}
          </section>
          </div>
        <AudioTimeline
          onBoundary={(index,end,start,first)=>{
            const list=current.current
            if(!list[index+1]||list[index].end_ms===end&&list[index+1].start_ms===start)return
            lastChange.current=first?0:Date.now()
            setErrorMsg(null)
            setCues(prev=>prev.map((c,i)=>{
              if(i===index)return {...c,end_ms:end,locked:true,review:false}
              if(i===index+1)return {...c,start_ms:start,locked:true,review:false}
              return c
            }))
          }}
          tools={<>
            <button disabled={busy||!history.current.length} onClick={undo}>↶ 復原</button>
            <button disabled={busy||!cues.length} onClick={handleSaveEdits}>儲存</button>
            <button disabled={!cues.length} onClick={copySrt}>{copied?'已複製':'複製'}</button>
          </>}
          onTogglePlayback={togglePlayback}
          audioUrl={audioUrl}
          audioName={audioName}
          cues={cues}
          currentTimeMs={currentTimeMs}
          selectedCueIndex={selectedCueIndex}
          audioRef={audioRef}
          onTimeUpdateMs={setCurrentTimeMs}
          onSelectCue={setSelectedCueIndex}
          onUpdateCueTimes={handleUpdateCueTimes}
        />


        </main>
        {busy&&<div className="busy">{statusMsg||'處理中…'}</div>}
      </div>
    </div>
  )
}
export default App
