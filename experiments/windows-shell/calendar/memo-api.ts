/** Global main frame only. Memo revisions never substitute for calendar cursors. */
export type Memo = Readonly<{id:string; content:string; created_at:string; updated_at:string}>
type Identity = {session:string; epoch:string}
type Operation = Identity & {operation:string}
type Write = Operation & {expectedRevision:number}
export type MemoState = Identity & {revision:number; items:readonly Memo[]}
type Proof = {id:string; committedRevision:number}
export type MemoResult = Proof & {revision:number; replayed:boolean}
export type MemoReceipt = {revision:number} & (Proof | {id:null; committedRevision:null})

export interface MemoAPI {
  onExternalCreate?(callback:()=>void):()=>void
  memoState():Promise<MemoState>
  memoCreate(p:Write & {content:string}):Promise<MemoResult>
  memoUpdate(p:Write & {id:string; content:string}):Promise<MemoResult>
  memoDelete(p:Write & {id:string}):Promise<MemoResult>
  memoReceipt(p:Operation):Promise<MemoReceipt>
}

declare global {interface Window {calendarMemos?:MemoAPI}}
