import {useEffect,useRef,useState} from 'react'

export function Wave({url,width,left,span}:{url:string|null,width:number,left:number,span:number}){
  const canvas=useRef<HTMLCanvasElement>(null)
  const [peaks,set]=useState<Float32Array>()
  const [failed,fail]=useState(false)
  useEffect(()=>{
    set(undefined);fail(false)
    if(!url)return
    let alive=true
    const ctx=new OfflineAudioContext(1,1,16000)
    fetch(url).then(r=>r.arrayBuffer()).then(b=>ctx.decodeAudioData(b)).then(buffer=>{
      if(!alive)return
      const samples=buffer.getChannelData(0)
      const bars=new Float32Array(Math.ceil(samples.length/80))
      for(let i=0;i<samples.length;i++)bars[Math.floor(i/80)]=Math.max(bars[Math.floor(i/80)],Math.abs(samples[i]))
      set(bars)
    }).catch(()=>{if(alive)fail(true)})
    return ()=>{alive=false}
  },[url])
  useEffect(()=>{
    const c=canvas.current
    if(!c)return
    const draw=()=>{
      const w=c.width=c.clientWidth*2
      const g=c.getContext('2d')!
      const step=width/span
      g.fillStyle='#6c7a91'
      for(let t=Math.ceil(left/step/1000)*1000;t<(left+w/2)/step;t+=1000){
        const x=(t*step-left)*2
        g.fillRect(x,25,1,120)
        if(step>=.06||t%5000===0){g.font='21px monospace';g.fillText(Math.floor(t/60000)+':'+String(t/1000%60).padStart(2,'0'),x+5,21)}
      }
      if(!peaks)return
      g.fillStyle='#c66a16'
      for(let x=0;x<w;x+=4){
        const a=(left+x/2)/step/5
        let v=0
        for(let j=Math.floor(a);j<a+2/step/5;j++)v=Math.max(v,peaks[j]||0)
        const h=52*Math.sqrt(v)
        g.fillRect(x,87-h,3,2*h)
      }
    }
    const observer=new ResizeObserver(draw);observer.observe(c);draw()
    return ()=>observer.disconnect()
  },[left,peaks,span,width])
  return <><canvas height={144} ref={canvas}/>{url&&!peaks&&<small>{failed?'波形解碼失敗':'正在分析波形…'}</small>}</>
}
