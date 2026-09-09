/* ── LLM Provider Type ─────────────────────────────────────── */

export type LLMProvider = 'gemini' | 'nvidia';

/* ── SSE Event & Agent Types ───────────────────────────────────── */

export type AgentName =
  | 'parser'
  | 'component'
  | 'codegen'
  | 'validator'
  | 'debugger'
  | 'playwright'
  | 'langfuse'
  | 'orchestrator'
  | 'system';

export type AgentStatus = 'idle' | 'active' | 'complete' | 'error';

export type StageStatus = 'QUEUED' | 'RUNNING' | 'SUCCESS' | 'RETRYING' | 'FAILED';

export type EventType =
  | 'system'
  | 'agent_start'
  | 'agent_progress'
  | 'agent_complete'
  | 'handoff'
  | 'component'
  | 'code_gen'
  | 'visual_validation'
  | 'validation_result'
  | 'debug_fix'
  | 'fidelity_score'
  | 'langfuse_eval'
  | 'zip_ready'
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
  screenshot_url?: string;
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

export interface PlaywrightScore {
  score: number;
  original_screenshot?: string;
  generated_screenshot?: string;
  breakdown: Record<string, number>;
  details: string;
}

export interface LangfuseEvalResult {
  semantic_fidelity: number;
  code_cleanliness: number;
  requirement_alignment: number;
  overall: number;
  summary: string;
  trace_id?: string;
  trace_url?: string;
  run_url?: string;
}

export interface FilePair {
  html_content: string;
  md_content: string;
  comment: string;
}
