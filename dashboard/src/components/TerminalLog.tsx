import React, { useRef, useEffect } from 'react';
import { Terminal, Database } from 'lucide-react';
import type { SSEEvent } from '../types';

interface TerminalLogProps {
  logs: SSEEvent[];
}

const AGENT_COLOR_MAP: Record<string, string> = {
  parser: 'text-cyan-400',
  component: 'text-emerald-400',
  codegen: 'text-violet-400',
  validator: 'text-rose-400',
  debugger: 'text-orange-400',
  playwright: 'text-sky-400',
  langsmith: 'text-fuchsia-400',
  orchestrator: 'text-amber-400',
  system: 'text-slate-500',
};

export const TerminalLog: React.FC<TerminalLogProps> = ({ logs }) => {
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [logs.length]);

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center gap-2 px-1 mb-3">
        <div className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse-glow" />
        <h2 className="font-display text-[11px] tracking-[0.25em] text-slate-400 uppercase">
          Terminal Stream
        </h2>
        <div className="ml-auto flex items-center gap-1.5">
          <Database className="w-3 h-3 text-slate-600" />
          <span className="font-mono text-[10px] text-slate-600">Graphiti</span>
        </div>
      </div>

      <div
        ref={scrollRef}
        className="glass-panel glow-emerald flex-1 overflow-y-auto relative"
      >
        {/* Terminal header bar */}
        <div className="sticky top-0 z-10 flex items-center gap-2 px-3 py-2 border-b border-emerald-500/10 bg-slate-900/90 backdrop-blur-sm">
          <Terminal className="w-3.5 h-3.5 text-emerald-400/60" />
          <span className="font-mono text-[10px] text-emerald-400/60">sse://mission-control</span>
          <div className="ml-auto flex gap-1">
            <div className="w-2 h-2 rounded-full bg-red-500/40" />
            <div className="w-2 h-2 rounded-full bg-amber-500/40" />
            <div className="w-2 h-2 rounded-full bg-emerald-500/40" />
          </div>
        </div>

        {/* Log lines */}
        <div className="p-3 space-y-0.5">
          {logs.length === 0 ? (
            <div className="py-8 text-center">
              <Terminal className="w-6 h-6 text-slate-700 mx-auto mb-2" />
              <p className="font-mono text-[10px] text-slate-700">
                &gt; Waiting for SSE stream...
              </p>
              <p className="font-mono text-[10px] text-slate-800 mt-1 animate-pulse">
                █
              </p>
            </div>
          ) : (
            logs.map((log, idx) => {
              const agentColor = AGENT_COLOR_MAP[log.agent_name] || 'text-slate-500';
              const timestamp = new Date(log.timestamp).toLocaleTimeString('en-US', {
                hour12: false,
                hour: '2-digit',
                minute: '2-digit',
                second: '2-digit',
              });

              // Determine if this is a data-heavy event (show JSON)
              const hasData = log.data && Object.keys(log.data).length > 0;
              const isEdge = log.message.includes('EDGE:');
              const isComponent = log.event_type === 'component';

              return (
                <div
                  key={idx}
                  className="animate-slide-in-right group"
                  style={{ animationDelay: `${Math.min(idx * 10, 100)}ms` }}
                >
                  <div className="flex gap-2 py-0.5 hover:bg-white/[0.02] rounded px-1 -mx-1 transition-colors">
                    <span className="font-mono text-[10px] text-slate-700 shrink-0 select-none">
                      {timestamp}
                    </span>
                    <span className={`font-mono text-[10px] shrink-0 w-16 text-right ${agentColor}`}>
                      [{log.agent_name.slice(0, 6).toUpperCase().padEnd(6)}]
                    </span>
                    <span className="font-mono text-[10px] text-slate-400 break-all leading-relaxed">
                      {log.message}
                    </span>
                  </div>

                  {/* Inline JSON data for key events */}
                  {hasData && (isComponent || isEdge) && (
                    <div className="ml-[118px] mb-1">
                      <pre className="font-mono text-[9px] text-slate-600 bg-slate-900/50 rounded px-2 py-1 overflow-x-auto border border-slate-800/50">
                        {JSON.stringify(log.data, null, 2)}
                      </pre>
                    </div>
                  )}
                </div>
              );
            })
          )}

          {/* Blinking cursor at bottom */}
          {logs.length > 0 && (
            <div className="flex items-center gap-1 pt-1">
              <span className="font-mono text-[10px] text-emerald-400/60">&gt;</span>
              <div className="w-1.5 h-3 bg-emerald-400/60 animate-pulse" />
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
