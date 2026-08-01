import React from 'react';
import {
  ScanSearch,
  Puzzle,
  Code2,
  Loader2,
  CheckCircle2,
  Circle,
  AlertTriangle,
} from 'lucide-react';
import type { AgentState, AgentName } from '../types';

interface AgentRadarProps {
  agents: Record<AgentName, AgentState>;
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
    icon: <ScanSearch className="w-5 h-5" />,
    color: 'text-cyan-400',
    glowClass: 'glow-cyan',
    borderColor: 'border-cyan-500/30',
    bgAccent: 'bg-cyan-500/10',
    label: 'STRUCTURAL PARSER',
    stageNum: '01',
  },
  {
    key: 'component',
    icon: <Puzzle className="w-5 h-5" />,
    color: 'text-emerald-400',
    glowClass: 'glow-emerald',
    borderColor: 'border-emerald-500/30',
    bgAccent: 'bg-emerald-500/10',
    label: 'COMPONENT IDENTIFIER',
    stageNum: '02',
  },
  {
    key: 'codegen',
    icon: <Code2 className="w-5 h-5" />,
    color: 'text-violet-400',
    glowClass: 'glow-violet',
    borderColor: 'border-violet-500/30',
    bgAccent: 'bg-violet-500/10',
    label: 'CODE GENERATOR',
    stageNum: '03',
  },
];

const StatusIcon: React.FC<{ status: string; color: string }> = ({ status, color }) => {
  switch (status) {
    case 'active':
      return <Loader2 className={`w-4 h-4 ${color} animate-spin`} />;
    case 'complete':
      return <CheckCircle2 className="w-4 h-4 text-emerald-400" />;
    case 'error':
      return <AlertTriangle className="w-4 h-4 text-red-400" />;
    default:
      return <Circle className="w-4 h-4 text-slate-600" />;
  }
};

const StatusLabel: React.FC<{ status: string }> = ({ status }) => {
  const configs: Record<string, { text: string; color: string }> = {
    idle: { text: 'IDLE', color: 'text-slate-500' },
    active: { text: 'ACTIVE', color: 'text-cyan-400' },
    complete: { text: 'COMPLETE', color: 'text-emerald-400' },
    error: { text: 'ERROR', color: 'text-red-400' },
  };
  const cfg = configs[status] || configs.idle;
  return (
    <span className={`font-display text-[10px] tracking-[0.2em] ${cfg.color}`}>{cfg.text}</span>
  );
};

export const AgentRadar: React.FC<AgentRadarProps> = ({ agents }) => {
  return (
    <div className="flex flex-col gap-3 h-full">
      <div className="flex items-center gap-2 px-1 mb-1">
        <div className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-pulse-glow" />
        <h2 className="font-display text-[11px] tracking-[0.25em] text-slate-400 uppercase">
          Agent Telemetry
        </h2>
      </div>

      {AGENT_CONFIGS.map((cfg) => {
        const agent = agents[cfg.key];
        const isActive = agent.status === 'active';
        const isComplete = agent.status === 'complete';

        return (
          <div
            key={cfg.key}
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
                      cfg.key === 'parser'
                        ? 'rgba(6,182,212,0.1)'
                        : cfg.key === 'component'
                        ? 'rgba(16,185,129,0.1)'
                        : 'rgba(139,92,246,0.1)'
                    } 60deg, transparent 120deg)`,
                  }}
                />
              </div>
            )}

            {/* Card Content */}
            <div className="relative z-10 p-4">
              {/* Top row: stage number + icon + status */}
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2.5">
                  <span className="font-display text-[10px] text-slate-600 tracking-widest">
                    STAGE {cfg.stageNum}
                  </span>
                  <div className={`w-8 h-8 rounded-lg ${cfg.bgAccent} flex items-center justify-center ${cfg.color}`}>
                    {cfg.icon}
                  </div>
                </div>
                <StatusIcon status={agent.status} color={cfg.color} />
              </div>

              {/* Agent name */}
              <h3 className={`font-display text-xs tracking-[0.15em] mb-1 ${
                isActive || isComplete ? 'text-white' : 'text-slate-500'
              }`}>
                {cfg.label}
              </h3>

              {/* Status label */}
              <StatusLabel status={agent.status} />

              {/* Message count bar */}
              <div className="mt-3 flex items-center justify-between">
                <span className="font-mono text-[10px] text-slate-600">
                  MSG: {String(agent.messageCount).padStart(3, '0')}
                </span>
                <div className="flex gap-0.5">
                  {Array.from({ length: 8 }).map((_, i) => (
                    <div
                      key={i}
                      className={`w-1.5 h-3 rounded-sm transition-all duration-300 ${
                        i < Math.min(agent.messageCount, 8)
                          ? isActive
                            ? cfg.key === 'parser'
                              ? 'bg-cyan-400'
                              : cfg.key === 'component'
                              ? 'bg-emerald-400'
                              : 'bg-violet-400'
                            : isComplete
                            ? 'bg-emerald-400/60'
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
        );
      })}

      {/* Pipeline connector lines */}
      <div className="flex flex-col items-center gap-0 -mt-1">
        {[0, 1].map((i) => {
          const fromAgent = AGENT_CONFIGS[i];
          const toAgent = AGENT_CONFIGS[i + 1];
          const fromState = agents[fromAgent.key];
          const toState = agents[toAgent.key];
          const isHandoff = fromState.status === 'complete' && toState.status !== 'idle';

          return (
            <div key={i} className="flex items-center gap-2 py-1">
              <div className={`w-px h-4 ${isHandoff ? 'bg-cyan-500/50' : 'bg-slate-800'} transition-colors duration-500`} />
              {isHandoff && (
                <span className="font-mono text-[9px] text-cyan-500/60 animate-pulse">
                  HANDOFF
                </span>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
