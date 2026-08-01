import { useState, useCallback, useRef } from 'react';
import type {
  SSEEvent,
  AgentState,
  AgentName,
  GeneratedFile,
  ComponentInfo,
  PipelineStatus,
} from '../types';

interface MigrationStreamState {
  /** All log entries received */
  logs: SSEEvent[];
  /** Current status of each agent */
  agents: Record<AgentName, AgentState>;
  /** Generated code files */
  generatedFiles: GeneratedFile[];
  /** Discovered components */
  components: ComponentInfo[];
  /** Overall pipeline status */
  pipelineStatus: PipelineStatus;
  /** Is the SSE stream currently connected */
  isStreaming: boolean;
  /** Total events received */
  eventCount: number;
  /** Start the migration */
  startMigration: (htmlContent: string, mdContent: string) => void;
  /** Stop the stream */
  stopStream: () => void;
}

const INITIAL_AGENTS: Record<AgentName, AgentState> = {
  parser: {
    name: 'parser',
    displayName: 'Structural Parser',
    status: 'idle',
    messageCount: 0,
    lastMessage: 'Awaiting activation...',
  },
  component: {
    name: 'component',
    displayName: 'Component Identifier',
    status: 'idle',
    messageCount: 0,
    lastMessage: 'Awaiting activation...',
  },
  codegen: {
    name: 'codegen',
    displayName: 'Code Generator',
    status: 'idle',
    messageCount: 0,
    lastMessage: 'Awaiting activation...',
  },
  orchestrator: {
    name: 'orchestrator',
    displayName: 'Orchestrator',
    status: 'idle',
    messageCount: 0,
    lastMessage: 'System standby...',
  },
  system: {
    name: 'system',
    displayName: 'System',
    status: 'idle',
    messageCount: 0,
    lastMessage: '',
  },
};

export function useMigrationStream(): MigrationStreamState {
  const [logs, setLogs] = useState<SSEEvent[]>([]);
  const [agents, setAgents] = useState<Record<AgentName, AgentState>>({ ...INITIAL_AGENTS });
  const [generatedFiles, setGeneratedFiles] = useState<GeneratedFile[]>([]);
  const [components, setComponents] = useState<ComponentInfo[]>([]);
  const [pipelineStatus, setPipelineStatus] = useState<PipelineStatus>('standby');
  const [isStreaming, setIsStreaming] = useState(false);
  const [eventCount, setEventCount] = useState(0);
  const abortRef = useRef<AbortController | null>(null);

  const processEvent = useCallback((event: SSEEvent) => {
    // Add to log stream
    setLogs((prev) => [...prev, event]);
    setEventCount((prev) => prev + 1);

    // Update agent state
    const agentKey = event.agent_name as AgentName;
    if (agentKey in INITIAL_AGENTS) {
      setAgents((prev) => ({
        ...prev,
        [agentKey]: {
          ...prev[agentKey],
          status: event.event_type === 'agent_start' ? 'active'
                : event.event_type === 'agent_complete' ? 'complete'
                : event.status === 'error' ? 'error'
                : prev[agentKey].status === 'idle' && event.event_type !== 'handoff' ? 'active'
                : prev[agentKey].status,
          messageCount: prev[agentKey].messageCount + 1,
          lastMessage: event.message,
        },
      }));
    }

    // Collect generated files
    if (event.event_type === 'code_gen' && event.data?.content) {
      const file: GeneratedFile = {
        file_name: event.data.file_name as string,
        file_path: event.data.file_path as string,
        content: event.data.content as string,
        component_id: event.data.component_id as string,
        line_count: event.data.line_count as number,
      };
      setGeneratedFiles((prev) => [...prev, file]);
    }

    // Collect component info
    if (event.event_type === 'component' && event.data?.component_id) {
      const comp: ComponentInfo = {
        component_id: event.data.component_id as string,
        name: event.data.name as string,
        tag: event.data.tag as string,
        semantic_purpose: event.data.semantic_purpose as string,
        tailwind: event.data.tailwind as string,
        props_count: event.data.props_count as number,
        state_count: event.data.state_count as number,
        children_count: event.data.children_count as number,
      };
      setComponents((prev) => [...prev, comp]);
    }

    // Pipeline status transitions
    if (event.event_type === 'pipeline_complete') {
      setPipelineStatus('complete');
      setIsStreaming(false);
    } else if (event.event_type === 'error') {
      setPipelineStatus('error');
      setIsStreaming(false);
    }
  }, []);

  const startMigration = useCallback(
    async (htmlContent: string, mdContent: string) => {
      // Reset state
      setLogs([]);
      setAgents({ ...INITIAL_AGENTS });
      setGeneratedFiles([]);
      setComponents([]);
      setPipelineStatus('orbiting');
      setIsStreaming(true);
      setEventCount(0);

      // Abort any previous stream
      if (abortRef.current) {
        abortRef.current.abort();
      }

      const controller = new AbortController();
      abortRef.current = controller;

      try {
        const response = await fetch('/api/migrate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            html_content: htmlContent,
            md_content: mdContent,
          }),
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error(`Server returned ${response.status}`);
        }

        const reader = response.body?.getReader();
        if (!reader) throw new Error('No readable stream');

        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });

          // Parse SSE chunks
          const lines = buffer.split('\n\n');
          buffer = lines.pop() || '';

          for (const chunk of lines) {
            const dataLine = chunk
              .split('\n')
              .find((line) => line.startsWith('data: '));
            if (dataLine) {
              try {
                const payload = JSON.parse(dataLine.slice(6)) as SSEEvent;
                processEvent(payload);
              } catch {
                // skip malformed JSON
              }
            }
          }
        }
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return; // intentional abort
        }
        setPipelineStatus('error');
        setIsStreaming(false);
        console.error('SSE stream error:', err);
      }
    },
    [processEvent]
  );

  const stopStream = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    setIsStreaming(false);
    setPipelineStatus('standby');
  }, []);

  return {
    logs,
    agents,
    generatedFiles,
    components,
    pipelineStatus,
    isStreaming,
    eventCount,
    startMigration,
    stopStream,
  };
}
