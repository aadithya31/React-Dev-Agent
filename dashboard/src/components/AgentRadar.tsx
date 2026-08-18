import React from 'react';
import {
  ScanSearch,
  Puzzle,
  Code2,
  ShieldCheck,
  Bug,
  MonitorPlay,
  FlaskConical,
  Loader2,
  CheckCircle2,
  Circle,
  AlertTriangle,
  RotateCcw,
} from 'lucide-react';
import type { AgentState, AgentName } from '../types';

interface AgentRadarProps {
  agents: Record<AgentName, AgentState>;
  debugLoopCount?: number;
  playwrightScore?: number | null;
}

const AGENT_CONFIGS: {
  key: AgentName;
  icon: React.ReactNode;
  color: string;
  glowClass: string;
  borderColor: string;
  bgAccent: string;
  label: string;
  stageNum: string;
}[] = [
  {
    key: 'parser',
    icon: <ScanSearch className="w-4 h-4" />,
    color: 'text-cyan-400',
    glowClass: 'glow-cyan',
    borderColor: 'border-cyan-500/30',
    bgAccent: 'bg-cyan-500/10',
    label: 'STRUCTURAL IDENTIFIER',
    stageNum: '01',
  },
  {
    key: 'component',
    icon: <Puzzle className="w-4 h-4" />,
    color: 'text-emerald-400',
    glowClass: 'glow-emerald',
    borderColor: 'border-emerald-500/30',
    bgAccent: 'bg-emerald-500/10',
    label: 'COMPONENT IDENTIFIER',
    stageNum: '02',
  },
  {
    key: 'codegen',
    icon: <Code2 className="w-4 h-4" />,
    color: 'text-violet-400',
    glowClass: 'glow-violet',
    borderColor: 'border-violet-500/30',
    bgAccent: 'bg-violet-500/10',
    label: 'CODE GENERATOR',
    stageNum: '03',
  },
  {
    key: 'validator',
    icon: <ShieldCheck className="w-4 h-4" />,
    color: 'text-rose-400',
    glowClass: 'glow-rose',
    borderColor: 'border-rose-500/30',
    bgAccent: 'bg-rose-500/10',
    label: 'CODE VALIDATOR',
    stageNum: '04',
  },
  {
    key: 'debugger',
    icon: <Bug className="w-4 h-4" />,
    color: 'text-orange-400',
    glowClass: 'glow-orange',
    borderColor: 'border-orange-500/30',
    bgAccent: 'bg-orange-500/10',
    label: 'DEBUGGER',
    stageNum: '05',
  },
  {
    key: 'playwright',
    icon: <MonitorPlay className="w-4 h-4" />,
    color: 'text-sky-400',
    glowClass: 'glow-sky',
    borderColor: 'border-sky-500/30',
    bgAccent: 'bg-sky-500/10',
    label: 'VISUAL VALIDATOR',
    stageNum: '06',
  },
  {
    key: 'langsmith',
    icon: <FlaskConical className="w-4 h-4" />,
    color: 'text-fuchsia-400',
    glowClass: 'glow-fuchsia',
    borderColor: 'border-fuchsia-500/30',
    bgAccent: 'bg-fuchsia-500/10',
    label: 'LLM EVAL',
    stageNum: '07',
  },
];

const GLOW_COLORS: Record<string, string> = {
  parser: 'rgba(6,182,212,0.1)',
  component: 'rgba(16,185,129,0.1)',
  codegen: 'rgba(139,92,246,0.1)',
  validator: 'rgba(244,63,94,0.1)',
  debugger: 'rgba(249,115,22,0.1)',
  playwright: 'rgba(14,165,233,0.1)',
  langsmith: 'rgba(217,70,239,0.1)',
};

const BAR_COLORS: Record<string, string> = {
  parser: 'bg-cyan-400',
  component: 'bg-emerald-400',
  codegen: 'bg-violet-400',
  validator: 'bg-rose-400',
  debugger: 'bg-orange-400',
  playwright: 'bg-sky-400',
  langsmith: 'bg-fuchsia-400',
};

const StatusIcon: React.FC<{ status: string; color: string }> = ({ status, color }) => {
  switch (status) {
    case 'active':
      return <Loader2 className={`w-3.5 h-3.5 ${color} animate-spin`} />;
    case 'complete':
      return <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />;
    case 'error':
      return <AlertTriangle className="w-3.5 h-3.5 text-red-400" />;
    default:
      return <Circle className="w-3.5 h-3.5 text-slate-700" />;
  }
};

const StatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const configs: Record<string, { text: string; color: string; bg: string }> = {
    idle: { text: 'QUEUED', color: 'text-slate-500', bg: 'bg-slate-500/10' },
    active: { text: 'RUNNING', color: 'text-cyan-400', bg: 'bg-cyan-500/10' },
    complete: { text: 'SUCCESS', color: 'text-emerald-400', bg: 'bg-emerald-500/10' },
    error: { text: 'FAILED', color: 'text-red-400', bg: 'bg-red-500/10' },
  };
  const cfg = configs[status] || configs.idle;
  return (
    <span className={`font-display text-[8px] tracking-[0.15em] px-1.5 py-0.5 rounded ${cfg.color} ${cfg.bg}`}>
      {cfg.text}
    </span>
  );
};

export const AgentRadar: React.FC<AgentRadarProps> = ({ agents, debugLoopCount = 0, playwrightScore }) => {
  return (
    <div className="flex flex-col gap-1.5 h-full overflow-y-auto pr-1">
      <div className="flex items-center gap-2 px-1 mb-1">
        <div className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-pulse-glow" />
        <h2 className="font-display text-[10px] tracking-[0.25em] text-slate-400 uppercase">
          07-Stage Telemetry
        </h2>
      </div>

      {AGENT_CONFIGS.map((cfg, index) => {
        const agent = agents[cfg.key];
        const isActive = agent.status === 'active';
        const isComplete = agent.status === 'complete';
        const isError = agent.status === 'error';

        return (
          <React.Fragment key={cfg.key}>
            <div
              className={`glass-panel relative overflow-hidden transition-all duration-500 ${
                isActive ? cfg.glowClass : ''
              } ${isActive ? 'scale-[1.01]' : ''}`}
            >
              {/* Radar sweep animation */}
              {isActive && (
                <div className="absolute inset-0 pointer-events-none overflow-hidden rounded-xl">
                  <div
                    className="absolute w-full h-full animate-radar origin-center"
                    style={{
                      background: `conic-gradient(from 0deg, transparent 0deg, ${
                        GLOW_COLORS[cfg.key] || 'rgba(6,182,212,0.1)'
                      } 60deg, transparent 120deg)`,
                    }}
                  />
                </div>
              )}

              {/* Card Content */}
              <div className="relative z-10 px-3 py-2.5">
                {/* Top row: stage number + icon + status */}
                <div className="flex items-center justify-between mb-1.5">
                  <div className="flex items-center gap-2">
                    <span className="font-display text-[8px] text-slate-600 tracking-widest">
                      STAGE {cfg.stageNum}
                    </span>
                    <div className={`w-6 h-6 rounded-md ${cfg.bgAccent} flex items-center justify-center ${cfg.color}`}>
                      {cfg.icon}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <StatusBadge status={agent.status} />
                    <StatusIcon status={agent.status} color={cfg.color} />
                  </div>
                </div>

                {/* Agent name */}
                <h3 className={`font-display text-[10px] tracking-[0.12em] mb-1 ${
                  isActive || isComplete ? 'text-white' : 'text-slate-500'
                }`}>
                  {cfg.label}
                </h3>

                {/* Stage 04: debug loop indicator */}
                {cfg.key === 'validator' && debugLoopCount > 0 && (
                  <div className="flex items-center gap-1 mb-1">
                    <RotateCcw className="w-3 h-3 text-rose-400" />
                    <span className="font-mono text-[9px] text-rose-400">
                      LOOP {debugLoopCount}/3
                    </span>
                  </div>
                )}

                {/* Stage 06: fidelity score inline */}
                {cfg.key === 'playwright' && playwrightScore != null && isComplete && (
                  <div className="flex items-center gap-1 mb-1">
                    <span className={`font-mono text-[10px] font-bold ${
                      playwrightScore >= 70 ? 'text-emerald-400' :
                      playwrightScore >= 40 ? 'text-amber-400' : 'text-red-400'
                    }`}>
                      {playwrightScore}/100
                    </span>
                    <span className="font-mono text-[8px] text-slate-600">FIDELITY</span>
                  </div>
                )}

                {/* Message count bar */}
                <div className="flex items-center justify-between mt-1">
                  <span className="font-mono text-[9px] text-slate-600">
                    MSG: {String(agent.messageCount).padStart(3, '0')}
                  </span>
                  <div className="flex gap-0.5">
                    {Array.from({ length: 6 }).map((_, i) => (
                      <div
                        key={i}
                        className={`w-1 h-2.5 rounded-sm transition-all duration-300 ${
                          i < Math.min(agent.messageCount, 6)
                            ? isActive
                              ? BAR_COLORS[cfg.key] || 'bg-cyan-400'
                              : isComplete
                              ? 'bg-emerald-400/60'
                              : isError
                              ? 'bg-red-400/60'
                              : 'bg-slate-700'
                            : 'bg-slate-800'
                        }`}
                      />
                    ))}
                  </div>
                </div>
              </div>

              {/* Complete overlay */}
              {isComplete && (
                <div className="absolute inset-0 bg-emerald-500/[0.03] pointer-events-none rounded-xl" />
              )}
            </div>

            {/* Connector line between stages */}
            {index < AGENT_CONFIGS.length - 1 && (
              <div className="flex items-center justify-center h-3">
                <div className={`w-px h-full transition-colors duration-500 ${
                  isComplete && agents[AGENT_CONFIGS[index + 1].key].status !== 'idle'
                    ? 'bg-cyan-500/50'
                    : 'bg-slate-800'
                }`} />
                {isComplete && agents[AGENT_CONFIGS[index + 1].key].status !== 'idle' && (
                  <span className="font-mono text-[7px] text-cyan-500/60 animate-pulse ml-1 absolute">
                    ▼
                  </span>
                )}
              </div>
            )}
          </React.Fragment>
        );
      })}
    </div>
  );
};
