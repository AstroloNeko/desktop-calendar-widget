export interface Candidate {id:string;title:string;date?:string;end?:string;schedule?:string;time?:string;done?:boolean}
export interface Card {destructive:boolean;confirmLabel:string;operation_id:string;revision:string|number;status:string;stage?:string;description:string;lines:string[]}
export interface Snapshot {
  busy:false;sid:string;epoch:string;version:string;page:number;total:number;status:string;feedback:string;errorCode?:string
  sessions:{session_id:string;label:string}[];messages:{message_id:string;role:string;content:string}[]
  candidates:Candidate[];card:Card|null;result:{goal_satisfied?:boolean;committed?:boolean;operation_id?:string}
}
type Reply=Snapshot|{busy:true}
type Method='agentSend'|'agentNew'|'agentClear'|'agentSelect'|'agentConfirm'|'agentCancel'
type AgentAPI=Record<Method|'agentState',(args:Record<string,string>)=>Promise<Reply>> & {
  agentResult(p:Record<string,string>):Promise<{known?:boolean;busy?:boolean;message?:string;status?:string}>
  open(sid:string):Promise<void>;onSession?(f:(sid:string)=>void):()=>void
  standalone:boolean;changed(f:()=>void):()=>void
}
declare global {interface Window{calendarAgent:AgentAPI}}
export class ChatClient {
  data:Snapshot|null=null
  busy=false
  error=''
  private active=false
  private reading=0
  private sending=false
  private sid='latest'
  private page=0
  private off:(()=>void)[]=[]
  private agent:AgentAPI
  private connection:Pick<Window['bridge'],'connect'|'offline'>
  private update:()=>void
  receipt:Record<string,string>|null=null
  constructor(agent:AgentAPI,connection:Pick<Window['bridge'],'connect'|'offline'>,update:()=>void,sid='latest'){
    this.agent=agent;this.connection=connection;this.update=update;this.sid=sid
  }
  async openWindow(){
    if(!this.data)return
    try{await this.agent.open(this.data.sid)}
    catch(e){if(this.active){this.error=String(e);this.update()}}
  }
  async inspectReceipt(){
    if(!this.receipt)return
    try{
      const reply=await this.agent.agentResult(this.receipt)
      if(this.active){this.error=reply.busy?'请求仍在处理':reply.known?(reply.message||reply.status||'已找到回执'):'尚无可核验结果，请核对日历。';this.update()}
    }catch(e){if(this.active){this.error=String(e);this.update()}}
  }
  mount(){
    this.active=true
    this.off=[this.agent.changed(()=>void this.read()),this.connection.offline(()=>{
      this.reading++;this.data=null;this.busy=false
      this.error='后端已断开，请重连并核对历史和操作结果。';this.update()
    })]
    const offSession=this.agent.onSession?.(sid=>{
      if(this.data)void this.read(sid,0)
      else{this.sid=sid;this.page=0}
    })
    if(offSession)this.off.push(offSession)
    void this.connect()
  }
  dispose(){this.active=false;this.reading++;this.off.splice(0).forEach(off=>off())}
  async connect(){
    try{await this.connection.connect();if(this.active){this.error='';await this.read()}}
    catch(e){if(this.active){this.error=String(e);this.update()}}
  }
  private apply(value:Reply){
    this.busy=value.busy||this.sending
    if(!value.busy){this.data=value;this.sid=value.sid;this.page=value.page}
    this.update()
  }
  async read(sid=this.sid,page=this.page){
    if(sid!==this.sid){this.receipt=null}
    if(sid!==this.sid||page!==this.page){this.busy=true;this.update()}
    this.sid=sid;this.page=page
    const ticket=++this.reading
    try{
      const result=await this.agent.agentState({sid,page:String(page)})
      if(this.active&&ticket===this.reading)this.apply(result)
    }catch(e){if(this.active&&ticket===this.reading){this.error=String(e);this.data=null;this.update()}}
  }
  async action(method:Method,extra:Record<string,string>={}){
    const snapshot=this.data
    if(!this.active||!snapshot||snapshot.sid!==this.sid||this.busy||this.sending)return false
    this.sending=true;this.busy=true;this.error='';this.update()
    try{
      const result=await this.agent[method]({sid:snapshot.sid,version:snapshot.version,...extra})
      if(method==='agentNew'||method==='agentClear')this.receipt=null
      if(this.active&&this.sid===snapshot.sid){this.reading++;this.sending=false;this.apply(result)}
      return !result.busy
    }catch(e){
      if(this.active){
        if(String(e).includes('execution_uncertain')&&(extra.request||extra.operation)){
          this.receipt={epoch:snapshot.epoch,sid:snapshot.sid,kind:extra.request?'request':'operation',ref:extra.request||extra.operation}
        }
        this.error=String(e).includes('execution_uncertain')?'执行结果未知。请重连并核对日历与操作回执。':String(e)
        const explanation=this.error
        await this.read()
        if(this.active)this.error=explanation
      }
      return false
    }finally{this.sending=false;if(this.active){this.busy=false;this.update()}}
  }
  send(message:string){return this.action('agentSend',{message,request:crypto.randomUUID()})}
  decide(confirm:boolean){
    const card=this.data?.card
    if(card?.status==='pending')return this.action(confirm?'agentConfirm':'agentCancel',{operation:card.operation_id,revision:String(card.revision)})
  }
}
