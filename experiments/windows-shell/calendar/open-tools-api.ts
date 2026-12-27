export type OpenToolKind = 'cli' | 'mcp'

export type OpenToolScope =
  | 'events.read'
  | 'categories.read'
  | 'events.create'
  | 'events.update'
  | 'events.complete'
  | 'memos.create'

export interface OpenToolGrant {
  id: string
  kind: OpenToolKind
  label: string
  scopes: OpenToolScope[]
}

export interface OpenToolsState {
  timeAccess?: 'read' | 'readWrite'
  development?: boolean
  agent: boolean
  listening: boolean
  grants: OpenToolGrant[]
  dcalPath?: string | null
  listenError?: string | null
}

export interface OpenToolGrantRequest {
  kind: OpenToolKind
  label: string
  scopes: OpenToolScope[]
}

export interface OpenToolGrantResponse {
  id: string
}

export type OpenToolRevokeResponse =
  | {ok: true}
  | {id: string; revoked: true; cleanupRequired: true}

// Controlled main-frame-only interface exposed by Main / Preload (OI-5).
// Intentionally excludes toolsDecision, approval tickets, raw tokens, and file paths.
export interface OpenToolsAPI {
  toolsState(p: Record<string, never>): Promise<OpenToolsState>
  toolsAgent(p: {enabled: boolean}): Promise<{ok: boolean}>
  toolsGrant(p: OpenToolGrantRequest): Promise<OpenToolGrantResponse>
  toolsRevoke(p: {id: string}): Promise<OpenToolRevokeResponse>
  onChanged?(callback: () => void): () => void
  dcalPath?: string | null
}

declare global {
  interface Window {
    calendarTools?: OpenToolsAPI
  }
}
