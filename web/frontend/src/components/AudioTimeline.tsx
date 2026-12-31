import {Wave} from './Wave'
import { useEffect, useMemo, useRef, useState } from 'react';
import type { SubtitleCue } from '../types/subtitle';
import { formatMsToSrt } from '../utils/srt';

interface AudioTimelineProps {
  tools: React.ReactNode;
  onBoundary: (index:number,end:number,start:number,first:boolean)=>void;
  onTogglePlayback: () => void;
  audioUrl: string | null;
  audioName: string | null;
  cues: SubtitleCue[];
  currentTimeMs: number;
  selectedCueIndex: number | null;
  audioRef: React.RefObject<HTMLAudioElement>;
  onTimeUpdateMs: (ms: number) => void;
  onSelectCue: (index: number) => void;
  onUpdateCueTimes: (index: number, startMs: number, endMs: number) => void;
}

type DragMode = 'move' | 'start' | 'end';

interface DragState {
  cueIndex: number;
  mode: DragMode;
  originClientX: number;
  initialStartMs: number;
  initialEndMs: number;
}

export function AudioTimeline({
  tools, onBoundary,
  onTogglePlayback,
  audioUrl,
  audioName,
  cues,
  currentTimeMs,
  selectedCueIndex,
  audioRef,
  onTimeUpdateMs,
  onSelectCue,
  onUpdateCueTimes,
}: AudioTimelineProps) {
  const [volume,setVolume] = useState(1);
  const [playing, setPlaying] = useState(false);
  useEffect(() => setPlaying(false), [audioUrl]);
  const [durationMs, setDurationMs] = useState<number>(0);
  const [playbackRate, setPlaybackRate] = useState<number>(1);
  const [dragState, setDragState] = useState<DragState | null>(null);
  const trackRef = useRef<HTMLDivElement>(null);

  const totalSpanMs = useMemo(() => {
    const lastCueEnd = cues.length > 0 ? Math.max(...cues.map((c) => c.end_ms)) : 0;
    return Math.max(durationMs, lastCueEnd, 5000);
  }, [durationMs, cues]);

  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.playbackRate = playbackRate;
    }
  }, [playbackRate, audioRef]);

  useEffect(() => {
    if (!dragState) return;

    const handlePointerMove = (event: PointerEvent) => {
      const track = trackRef.current;
      if (!track) return;
      const rect = track.getBoundingClientRect();
      if (rect.width <= 0) return;

      const deltaPx = event.clientX - dragState.originClientX;
      const deltaMs = Math.round((deltaPx / rect.width) * totalSpanMs);
      const index = dragState.cueIndex;
      const lower = cues[index - 1]?.end_ms ?? 0;
      const upper = cues[index + 1]?.start_ms ?? totalSpanMs;
      const span = dragState.initialEndMs - dragState.initialStartMs;
      const minCueDuration = Math.min(80, span);
      if (upper - lower < minCueDuration) return;

      if (dragState.mode === 'move') {
        if (upper - lower < span) return;
        const nextStart = Math.max(lower, Math.min(upper - span, dragState.initialStartMs + deltaMs));
        onUpdateCueTimes(dragState.cueIndex, nextStart, nextStart + span);
      } else if (dragState.mode === 'start') {
        const nextStart = Math.max(
          lower,
          Math.min(dragState.initialEndMs - minCueDuration, dragState.initialStartMs + deltaMs),
        );
        onUpdateCueTimes(dragState.cueIndex, nextStart, dragState.initialEndMs);
      } else {
        const nextEnd = Math.min(
          upper,
          Math.max(dragState.initialStartMs + minCueDuration, dragState.initialEndMs + deltaMs),
        );
        onUpdateCueTimes(dragState.cueIndex, dragState.initialStartMs, nextEnd);
      }
    };

    const handlePointerUp = () => {
      setDragState(null);
    };

    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', handlePointerUp);
    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', handlePointerUp);
    };
  }, [dragState, totalSpanMs, onUpdateCueTimes, cues]);

  const [zoom,scale]=useState(90)
  const [left,scroll]=useState(0)
  const width=totalSpanMs*zoom/1000
  const viewport=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    const v=viewport.current
    if(!v||dragState)return
    const x=currentTimeMs*zoom/1000
    if(x<v.scrollLeft||x>v.scrollLeft+v.clientWidth)v.scrollLeft=Math.max(0,x-v.clientWidth/4)
  },[currentTimeMs,zoom])
  useEffect(()=>{setDurationMs(0)},[audioUrl])
  const activeCue = cues.find(
    (cue) => currentTimeMs >= cue.start_ms && currentTimeMs < cue.end_ms,
  );

  const activeIndex = activeCue ? activeCue.index - 1 : null
  useEffect(() => {
    if (!playing || dragState || activeIndex === null) return
    if (document.activeElement?.closest('.rows input')) return
    onSelectCue(activeIndex)
    document.getElementById("row" + activeIndex)?.scrollIntoView({block: "nearest"})
  }, [activeIndex, playing, dragState, onSelectCue])

  const skip = (seconds:number) => {
    const player=audioRef.current
    if(player)player.currentTime=Math.max(0,Math.min(player.duration||0,player.currentTime+seconds))
  }
  const boundary = useRef<{
    x:number;end:number;start:number;min:number;max:number;first:boolean
  } | null>(null)
  const handleTrackClick = (event: React.MouseEvent<HTMLDivElement>) => {
    if (dragState) return;
    const track = trackRef.current;
    if (!track) return;
    const rect = track.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
    const targetMs = Math.round(ratio * totalSpanMs);
    if (audioRef.current) {
      audioRef.current.currentTime = targetMs / 1000;
    }
    onTimeUpdateMs(targetMs);
  };

  return (
    <section className="audio-timeline-panel" aria-label="純音訊播放器與字幕時間軸">
      <div className="audio-player-row">
        <button type="button" className="primary" title="播放或暫停（空白鍵）"
          aria-keyshortcuts="Space" onClick={onTogglePlayback}>
          {playing ? 'Ⅱ 暫停' : '▶ 播放'}
        </button>
        <select aria-label="播放速度" value={playbackRate} onChange={e=>setPlaybackRate(+e.target.value)}>
          {[0.75,1,1.25,1.5].map(n=><option key={n} value={n}>{n}×</option>)}
        </select>
        <button title="倒退 3 秒" onClick={()=>skip(-3)}>−3s</button>
        <button title="前進 3 秒" onClick={()=>skip(3)}>+3s</button>
        <input type="range" aria-label="音量" title="音量" min="0" max="1" step="0.01" value={volume}
          onChange={e=>{
            const level=Number(e.target.value)
            setVolume(level)
            if(audioRef.current)audioRef.current.volume=level
          }}/>
        <span title={audioName||''} className="timecode-readout">{formatMsToSrt(currentTimeMs)} / {formatMsToSrt(durationMs)}</span>
        <div className="timeline-tools">{tools}</div>
        <label>縮放 <input aria-label="時間軸縮放" type="range" min="20" max="300" value={zoom} onChange={e=>scale(+e.target.value)}/></label>
      </div>
      {audioUrl ? (
        <audio
          key={audioUrl}
          ref={audioRef}
          controls
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
          src={audioUrl}
          className="audio-element"
          onLoadedMetadata={(e) => {
            const dur = e.currentTarget.duration;
            if (Number.isFinite(dur)) setDurationMs(Math.round(dur * 1000));
            e.currentTarget.volume = volume;
            e.currentTarget.playbackRate = playbackRate;
          }}
          onSeeked={e => onTimeUpdateMs(Math.round(e.currentTarget.currentTime * 1000))}
          onTimeUpdate={(e) => {
            onTimeUpdateMs(Math.round(e.currentTarget.currentTime * 1000));
          }}
        />
      ) : (
        <div className="audio-placeholder">
          上傳音訊檔即可於此試聽並拖拉時間軸（不需影片畫面）
        </div>
      )}

      <div className="viewport" ref={viewport} onScroll={e=>scroll(e.currentTarget.scrollLeft)}>
      <div style={{width}}
        ref={trackRef}
        className="timeline-track"
        onClick={handleTrackClick}
        role="slider"
        aria-label="字幕時間軸拖拉區"
        aria-valuemin={0}
        aria-valuemax={totalSpanMs}
        aria-valuenow={currentTimeMs}
      >
        <Wave url={audioUrl} width={width} left={left} span={totalSpanMs}/>
        {cues.map((cue, idx) => {
          const leftPct = (cue.start_ms / totalSpanMs) * 100;
          const widthPct = Math.max(0, ((cue.end_ms - cue.start_ms) / totalSpanMs) * 100);
          const isSelected = selectedCueIndex === idx;
          const isPlaying = activeCue?.index === cue.index;

          return (
            <div
              key={`${cue.index}-${idx}`}
              className={`timeline-cue ${isSelected ? 'selected' : ''} ${isPlaying ? 'playing' : ''}`}
              style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
              title={`#${cue.index} ${formatMsToSrt(cue.start_ms)} → ${formatMsToSrt(cue.end_ms)}\n${cue.text}`}
              onClick={(e) => {
                e.stopPropagation();
                onSelectCue(idx);
                if (audioRef.current) {
                  audioRef.current.currentTime = cue.start_ms / 1000;
                }
                onTimeUpdateMs(cue.start_ms);
              }}
              onPointerDown={(e) => {
                e.stopPropagation();
                onSelectCue(idx);
                setDragState({
                  cueIndex: idx,
                  mode: 'move',
                  originClientX: e.clientX,
                  initialStartMs: cue.start_ms,
                  initialEndMs: cue.end_ms,
                });
              }}
            >
              <div
                className="timeline-handle left"
                title="拖拉調整開始時間"
                onPointerDown={(e) => {
                  e.stopPropagation();
                  onSelectCue(idx);
                  setDragState({
                    cueIndex: idx,
                    mode: 'start',
                    originClientX: e.clientX,
                    initialStartMs: cue.start_ms,
                    initialEndMs: cue.end_ms,
                  });
                }}
              />
              <span className="timeline-cue-label">#{cue.index} {cue.text}</span>
              <div
                className="timeline-handle right"
                title="拖拉調整結束時間"
                onPointerDown={(e) => {
                  e.stopPropagation();
                  onSelectCue(idx);
                  setDragState({
                    cueIndex: idx,
                    mode: 'end',
                    originClientX: e.clientX,
                    initialStartMs: cue.start_ms,
                    initialEndMs: cue.end_ms,
                  });
                }}
              />
            </div>
          );
        })}

        {cues.slice(0,-1).map((cue,i)=>{
          const next=cues[i+1]
          const middle=(cue.end_ms+next.start_ms)/2
          return <div key={i} className="boundary" title="同步拖動前句出點和後句入點"
            style={{left:middle/totalSpanMs*100+'%'}}
            onClick={e=>e.stopPropagation()}
            onPointerDown={e=>{
              if(e.button!==0)return
              e.stopPropagation()
              e.preventDefault()
              audioRef.current?.pause()
              e.currentTarget.setPointerCapture(e.pointerId)
              e.currentTarget.classList.add('dragging')
              onSelectCue(i)
              boundary.current={x:e.clientX,end:cue.end_ms,start:next.start_ms,
                min:Math.min(0,cue.start_ms+80-cue.end_ms),
                max:Math.max(0,next.end_ms-80-next.start_ms),first:true}
            }}
            onPointerMove={e=>{
              const d=boundary.current
              if(!d||!e.currentTarget.hasPointerCapture(e.pointerId))return
              const delta=Math.max(d.min,Math.min(d.max,Math.round((e.clientX-d.x)*1000/zoom)))
              if(!delta&&d.first)return
              onBoundary(i,d.end+delta,d.start+delta,d.first)
              d.first=false
            }}
            onLostPointerCapture={e=>{
              boundary.current=null
              e.currentTarget.classList.remove('dragging')
            }}>↔</div>
        })}
        <div
          className="timeline-playhead"
          style={{ left: `${Math.min(100, (currentTimeMs / totalSpanMs) * 100)}%` }}
        />
      </div>
      </div><p className="timeline-hint">
        拖曳兩句中間的 ↔ 同步調整出入點，保留原間隔。拖曳色塊邊緣可單獨調整。
      </p>
    </section>
  );
}
