export const softPlus={name:'柔弹+',k:600,z:.55,mass:2,shift:24,scale:95}
export const relaxed={...softPlus,name:'舒弹',k:440}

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
