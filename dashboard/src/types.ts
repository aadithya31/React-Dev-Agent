/* ── SSE Event & Agent Types ───────────────────────────────────── */

export type AgentName = 'parser' | 'component' | 'codegen' | 'orchestrator' | 'system';
export type AgentStatus = 'idle' | 'active' | 'complete' | 'error';
export type EventType =
  | 'system'
  | 'agent_start'
  | 'agent_progress'
  | 'agent_complete'
  | 'handoff'
  | 'component'
  | 'code_gen'
  | 'pipeline_complete'
  | 'error';

export type PipelineStatus = 'standby' | 'orbiting' | 'complete' | 'error';

export interface SSEEvent {
  event_type: EventType;
  agent_name: AgentName;
  status: AgentStatus;
  message: string;
  timestamp: string;
  data: Record<string, unknown>;
  session_id: string;
}

export interface AgentState {
  name: AgentName;
  displayName: string;
  status: AgentStatus;
  messageCount: number;
  lastMessage: string;
}

export interface GeneratedFile {
  file_name: string;
  file_path: string;
  content: string;
  component_id: string;
  line_count: number;
}

export interface ComponentInfo {
  component_id: string;
  name: string;
  tag: string;
  semantic_purpose: string;
  tailwind: string;
  props_count: number;
  state_count: number;
  children_count: number;
}
