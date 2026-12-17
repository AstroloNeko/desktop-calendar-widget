export const softPlus={name:'柔弹+',k:600,z:.55,mass:2,shift:24,scale:95}
export const relaxed={...softPlus,name:'舒弹',k:440}
export const chosenSpring={...softPlus,name:'定稿',k:200}

// Minification may turn 660ms into .66s. WAAPI numeric durations are always ms.
export function motionMs(token:string){
  const match=/^(\d*\.?\d+)(ms|s)$/i.exec(token.trim())
  if(!match)return 0
  const ms=Number(match[1])*(match[2].toLowerCase()==='s'?1000:1)
  return Number.isFinite(ms)?ms:0
}

// WAAPI extrapolates the last segment. Let the leading edge use the gutter
// at peak overshoot, leaving slightly more travel for the trailing edge.
export function slideFrames(from:DOMRect,to:DOMRect,track:DOMRect){
  const dx=from.left-to.left,dy=from.top-to.top
  const right=from.right-to.right,bottom=from.bottom-to.bottom
  const edge=(delta:number,space:number,size:number)=>{
    const travel=Math.min(Math.abs(delta),size*.78,50)
    // --motion-soft peaks at 1.1261. Round upward for subpixel bounds.
    return Math.sign(delta)*Math.min(travel,Math.max(0,space)/.127)
  }
  function transform(l:number,t:number,r:number,b:number){
    return `translate(${l}px,${t}px) scale(${1+(r-l)/to.width},${1+(b-t)/to.height})`
  }
  return [
    {transform:transform(dx,dy,right,bottom)},
    {offset:.98,transform:transform(
      .02*edge(dx,dx>0?to.left-track.left:Infinity,to.width),
      .02*edge(dy,dy>0?to.top-track.top:Infinity,to.height),
      .02*edge(right,right<0?track.right-to.right:Infinity,to.width),
      .02*edge(bottom,bottom<0?track.bottom-to.bottom:Infinity,to.height))},
    {transform:transform(0,0,0,0)}
  ]
}

// Unit step, zero initial velocity, underdamped or critically damped.
// Sample only on parameter changes. Chromium interpolates and reverses in-flight transitions.
export function springCurve(stiffness:number,ratio:number,mass=1){
  if(![stiffness,ratio,mass].every(Number.isFinite)||stiffness<=0||mass<=0||ratio<.5||ratio>1)
    throw RangeError('Invalid spring')
  const omega=Math.sqrt(stiffness/mass)
  const duration=Math.round(1000*(ratio>.95?7:6)/(ratio*omega))
  const d=Math.sqrt(1-ratio*ratio)
  const values=Array.from({length:41},(_,i)=>{
    if(i===40)return 1
    const t=omega*duration*i/40000
    const wave=d===0?1+t:Math.cos(d*t)+ratio*Math.sin(d*t)/d
    return Number((1-Math.exp(-ratio*t)*wave).toFixed(4))
  })
  return {duration,easing:'linear('+values.join(',')+')',overshoot:Math.round((Math.max(...values)-1)*1000)/10}
}
