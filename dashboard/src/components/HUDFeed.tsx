import React, { useRef, useEffect } from 'react';
import { ArrowRightLeft, Zap, Box, FileCode2, AlertCircle, Rocket, CheckCircle2, ShieldCheck, Bug, MonitorPlay, FlaskConical } from 'lucide-react';
import type { SSEEvent } from '../types';

interface HUDFeedProps {
  logs: SSEEvent[];
}

const EVENT_STYLES: Record<string, { icon: React.ReactNode; accentColor: string; bgColor: string }> = {
  system:           { icon: <Zap className="w-3.5 h-3.5" />,             accentColor: 'text-slate-400',   bgColor: 'bg-slate-500/10' },
  agent_start:      { icon: <Rocket className="w-3.5 h-3.5" />,          accentColor: 'text-cyan-400',    bgColor: 'bg-cyan-500/10' },
  agent_progress:   { icon: <Zap className="w-3.5 h-3.5" />,             accentColor: 'text-cyan-300',    bgColor: 'bg-cyan-500/5' },
  agent_complete:   { icon: <CheckCircle2 className="w-3.5 h-3.5" />,    accentColor: 'text-emerald-400', bgColor: 'bg-emerald-500/10' },
  handoff:          { icon: <ArrowRightLeft className="w-3.5 h-3.5" />,   accentColor: 'text-amber-400',   bgColor: 'bg-amber-500/10' },
  component:        { icon: <Box className="w-3.5 h-3.5" />,             accentColor: 'text-emerald-400', bgColor: 'bg-emerald-500/5' },
  code_gen:         { icon: <FileCode2 className="w-3.5 h-3.5" />,       accentColor: 'text-violet-400',  bgColor: 'bg-violet-500/10' },
  validation_result:{ icon: <ShieldCheck className="w-3.5 h-3.5" />,     accentColor: 'text-rose-400',    bgColor: 'bg-rose-500/10' },
  debug_fix:        { icon: <Bug className="w-3.5 h-3.5" />,             accentColor: 'text-orange-400',  bgColor: 'bg-orange-500/10' },
  fidelity_score:   { icon: <MonitorPlay className="w-3.5 h-3.5" />,     accentColor: 'text-sky-400',     bgColor: 'bg-sky-500/10' },
  langsmith_eval:   { icon: <FlaskConical className="w-3.5 h-3.5" />,    accentColor: 'text-fuchsia-400', bgColor: 'bg-fuchsia-500/10' },
  pipeline_complete:{ icon: <CheckCircle2 className="w-3.5 h-3.5" />,    accentColor: 'text-emerald-400', bgColor: 'bg-emerald-500/15' },
  error:            { icon: <AlertCircle className="w-3.5 h-3.5" />,     accentColor: 'text-red-400',     bgColor: 'bg-red-500/10' },
};

export const HUDFeed: React.FC<HUDFeedProps> = ({ logs }) => {
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [logs.length]);

  // Filter to only show milestone events (not raw element scans)
  const milestones = logs.filter(
    (log) =>
      log.event_type !== 'agent_progress' ||
      !log.message.trim().startsWith('🔍 DOM[') &&
      !log.message.trim().startsWith('📎 EDGE:')
  );

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center gap-2 px-1 mb-3">
        <div className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse-glow" />
        <h2 className="font-display text-[11px] tracking-[0.25em] text-slate-400 uppercase">
          Mission HUD — Live Feed
        </h2>
        <span className="font-mono text-[10px] text-slate-600 ml-auto">
          {milestones.length} events
        </span>
      </div>

      <div
        ref={scrollRef}
        className="glass-panel glow-amber flex-1 overflow-y-auto p-3 space-y-1.5 scanline-overlay relative"
      >
        {milestones.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-slate-600">
            <Rocket className="w-8 h-8 mb-3 opacity-30" />
            <p className="font-display text-xs tracking-widest">AWAITING LAUNCH</p>
            <p className="font-mono text-[10px] mt-1 text-slate-700">Load HTML payload and initiate migration</p>
          </div>
        ) : (
          milestones.map((log, idx) => {
            const style = EVENT_STYLES[log.event_type] || EVENT_STYLES.system;
            const isHandoff = log.event_type === 'handoff';
            const isPipelineComplete = log.event_type === 'pipeline_complete';
            const isStart = log.event_type === 'agent_start';
            const isComplete = log.event_type === 'agent_complete';
            const isFidelity = log.event_type === 'fidelity_score';
            const isEval = log.event_type === 'langsmith_eval';
            const isDebugFix = log.event_type === 'debug_fix';

            return (
              <div
                key={idx}
                className={`animate-fade-in-up rounded-lg px-3 py-2 transition-all ${style.bgColor} ${
                  isHandoff ? 'border border-amber-500/20 my-2 neon-pulse-border' : ''
                } ${isPipelineComplete ? 'border border-emerald-500/30 my-2' : ''} ${
                  isStart || isComplete ? 'border border-slate-700/30' : ''
                } ${isFidelity ? 'border border-sky-500/30 my-1' : ''} ${
                  isEval ? 'border border-fuchsia-500/30 my-1' : ''
                } ${isDebugFix ? 'border border-orange-500/20' : ''}`}
                style={{ animationDelay: `${Math.min(idx * 20, 200)}ms` }}
              >
                <div className="flex items-start gap-2.5">
                  <div className={`mt-0.5 ${style.accentColor} shrink-0`}>{style.icon}</div>
                  <div className="flex-1 min-w-0">
                    <p className={`font-mono text-[11px] leading-relaxed ${
                      isHandoff || isPipelineComplete ? 'text-white font-medium' : 'text-slate-300'
                    }`}>
                      {log.message}
                    </p>
                    <div className="flex items-center gap-2 mt-1">
                      <span className="font-mono text-[9px] text-slate-600">
                        {new Date(log.timestamp).toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' })}
                      </span>
                      <span className="font-mono text-[9px] text-slate-700">•</span>
                      <span className={`font-mono text-[9px] ${style.accentColor} uppercase`}>
                        {log.agent_name}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
