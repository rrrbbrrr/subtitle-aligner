import { useEffect, useState } from 'react';
import type { SubtitleCue } from '../types/subtitle';
import { formatMsToSrt, parseSrtTimeToMs } from '../utils/srt';

interface CueEditorProps {
  cues: SubtitleCue[];
  selectedCueIndex: number | null;
  currentTimeMs: number;
  onSelectCue: (index: number) => void;
  onPlayCue: (cue: SubtitleCue) => void;
  onUpdateCueText: (index: number, text: string) => void;
  onUpdateCueTimes: (index: number, startMs: number, endMs: number) => void;
  onSplitCue: (index: number) => void;
  onMergeWithNext: (index: number) => void;
  onDeleteCue: (index: number) => void;
}

interface TimecodeInputProps {
  label: string;
  valueMs: number;
  onCommitMs: (nextMs: number) => void;
}

function TimecodeInput({ label, valueMs, onCommitMs }: TimecodeInputProps) {
  const [draft, setDraft] = useState(() => formatMsToSrt(valueMs));
  const [invalid, setInvalid] = useState(false);

  useEffect(() => {
    setDraft(formatMsToSrt(valueMs));
    setInvalid(false);
  }, [valueMs]);

  const commit = () => {
    const parsed = parseSrtTimeToMs(draft);
    if (parsed === null) {
      setInvalid(true);
      return;
    }
    setInvalid(false);
    setDraft(formatMsToSrt(valueMs));onCommitMs(parsed);
  };

  return <input aria-label={label} className={invalid?'invalid':''} value={draft} onChange={e=>setDraft(e.target.value)}
    onBlur={()=>{if(draft!==formatMsToSrt(valueMs))commit()}}
    onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur();if(e.key==='Escape')setDraft(formatMsToSrt(valueMs))}}/>
}

export function CueEditor(p:CueEditorProps & {modes:React.ReactNode,onUnlock:(index:number)=>void}) {
  const [query,search]=useState('')
  const [review,filter]=useState(false)
  const rows=p.cues.map((c,i)=>({c,i})).filter(({c})=>
    (!review||c.review)&&(!query||c.text.toLowerCase().includes(query.toLowerCase())||String(c.index)===query))
  const idx=p.selectedCueIndex
  useEffect(()=>{
    if(idx!==null)document.getElementById('row'+idx)?.scrollIntoView({block:'nearest'})
  },[idx])
  return <>
    <div className="tools edit-tools">
      <h2>編輯字幕</h2>
      {idx!==null&&p.cues[idx]&&<>
        <button title="分割" aria-label="分割" onClick={()=>p.onSplitCue(idx)}>✂</button>
        <button title="合併下句" aria-label="合併下句" disabled={!p.cues[idx+1]} onClick={()=>p.onMergeWithNext(idx)}>⛓</button>
        <button title="刪除本句" aria-label="刪除本句" onClick={()=>p.onDeleteCue(idx)}>⌫</button>
        {p.cues[idx].locked&&<button onClick={()=>p.onUnlock(idx)}>解除鎖定</button>}
      </>}
      <button className={review?'active':''} onClick={()=>filter(!review)}>待檢查 {p.cues.filter(c=>c.review).length}</button>
      <small style={{marginLeft:'auto'}}>{rows.length} / {p.cues.length} 句</small>
      {p.modes}
      <input type="search" value={query} placeholder="搜尋字幕或編號" onChange={e=>search(e.target.value)}/>
    </div>
    <div className="grid head"><span>播放</span><span>開始</span><span>結束</span><span>字幕</span><span>字數</span></div>
    <div className="rows">
      {rows.map(({c,i})=><div key={i} id={'row'+i} className={'grid row '+(idx===i?'selected ':'')+(p.currentTimeMs>=c.start_ms&&p.currentTimeMs<c.end_ms?'playing':'')}
        onFocus={()=>p.onSelectCue(i)} onClick={()=>p.onSelectCue(i)}>
        <button onClick={()=>p.onPlayCue(c)}>▶ {i+1}</button>
        <TimecodeInput label="開始" valueMs={c.start_ms} onCommitMs={v=>p.onUpdateCueTimes(i,v,c.end_ms)}/>
        <TimecodeInput label="結束" valueMs={c.end_ms} onCommitMs={v=>p.onUpdateCueTimes(i,c.start_ms,v)}/>
        <input aria-label={'字幕 '+(i+1)} value={c.text} onChange={e=>p.onUpdateCueText(i,e.target.value)}/>
        <small className={c.review?'warn':''}>{c.locked?'已手調':c.review?'待檢查':Array.from(c.text).length}</small>
      </div>)}
      {!rows.length&&<p>沒有符合條件的字幕</p>}
    </div>
  </>
}
