import React from 'react';
import {
  Rocket,
  Radio,
  AlertTriangle,
  CheckCircle2,
  Activity,
  Wifi,
  WifiOff,
  Zap,
  X,
} from 'lucide-react';
import type { PipelineStatus } from '../types';

interface HeaderProps {
  pipelineStatus: PipelineStatus;
  isStreaming: boolean;
  eventCount: number;
  onLaunch: () => void;
  onStop: () => void;
  canLaunch: boolean;
}

const STATUS_CONFIG: Record<
  PipelineStatus,
  { label: string; color: string; icon: React.ReactNode; dotColor: string }
> = {
  standby: {
    label: 'STANDBY',
    color: 'text-slate-400',
    icon: <Radio className="w-4 h-4" />,
    dotColor: 'bg-slate-500',
  },
  orbiting: {
    label: 'ORBITING',
    color: 'text-cyan-400',
    icon: <Activity className="w-4 h-4 animate-pulse" />,
    dotColor: 'bg-cyan-400',
  },
  complete: {
    label: 'MISSION COMPLETE',
    color: 'text-emerald-400',
    icon: <CheckCircle2 className="w-4 h-4" />,
    dotColor: 'bg-emerald-400',
  },
  error: {
    label: 'SYSTEM FAULT',
    color: 'text-red-400',
    icon: <AlertTriangle className="w-4 h-4" />,
    dotColor: 'bg-red-400',
  },
};

export const Header: React.FC<HeaderProps> = ({
  pipelineStatus,
  isStreaming,
  eventCount,
  onLaunch,
  onStop,
  canLaunch,
}) => {
  const statusCfg = STATUS_CONFIG[pipelineStatus];

  return (
    <header className="glass-panel glow-cyan border-b border-cyan-500/20 px-6 py-3 flex items-center justify-between relative z-10"
      style={{ borderRadius: 0, borderTop: 'none', borderLeft: 'none', borderRight: 'none' }}
    >
      {/* Left: Logo + System Status */}
      <div className="flex items-center gap-6">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg bg-gradient-to-br from-cyan-500 to-violet-600 flex items-center justify-center shadow-lg shadow-cyan-500/20">
            <Zap className="w-5 h-5 text-white" />
          </div>
          <div>
            <h1 className="font-display text-sm font-bold tracking-widest text-white leading-none">
              REACT DEV AGENT
            </h1>
            <p className="text-[10px] tracking-[0.25em] text-slate-500 uppercase">
              Migration Command Center
            </p>
          </div>
        </div>

        <div className="h-8 w-px bg-slate-700/50" />

        <div className="flex items-center gap-2">
          <div className={`w-2 h-2 rounded-full ${statusCfg.dotColor} ${pipelineStatus === 'orbiting' ? 'animate-pulse' : ''}`} />
          <span className={`font-display text-xs tracking-widest ${statusCfg.color} flex items-center gap-1.5`}>
            {statusCfg.icon}
            SYSTEM STATUS: {statusCfg.label}
          </span>
        </div>
      </div>

      {/* Center: Metrics */}
      <div className="flex items-center gap-6">
        <div className="flex items-center gap-2">
          {isStreaming ? (
            <Wifi className="w-3.5 h-3.5 text-cyan-400 animate-pulse" />
          ) : (
            <WifiOff className="w-3.5 h-3.5 text-slate-600" />
          )}
          <span className="font-mono text-[11px] text-slate-400">
            SSE {isStreaming ? 'CONNECTED' : 'IDLE'}
          </span>
        </div>

        <div className="h-5 w-px bg-slate-700/50" />

        <div className="font-mono text-[11px] text-slate-500">
          STAGES: <span className="text-violet-400">07</span>
        </div>

        <div className="h-5 w-px bg-slate-700/50" />

        <div className="font-mono text-[11px] text-slate-500">
          EVENTS: <span className="text-cyan-400">{eventCount.toString().padStart(4, '0')}</span>
        </div>
      </div>

      {/* Right: Launch Button */}
      <div className="flex items-center gap-3">
        {isStreaming ? (
          <button
            onClick={onStop}
            className="flex items-center gap-2 px-4 py-2 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 font-display text-xs tracking-widest hover:bg-red-500/20 transition-all duration-200 cursor-pointer"
          >
            <X className="w-4 h-4" />
            ABORT
          </button>
        ) : (
          <button
            onClick={onLaunch}
            disabled={!canLaunch}
            className={`group flex items-center gap-2 px-5 py-2.5 rounded-lg font-display text-xs tracking-widest transition-all duration-300 cursor-pointer
              ${canLaunch
                ? 'bg-gradient-to-r from-cyan-600 to-violet-600 text-white shadow-lg shadow-cyan-500/25 hover:shadow-cyan-500/40 hover:scale-[1.02] active:scale-[0.98]'
                : 'bg-slate-800 text-slate-600 border border-slate-700 cursor-not-allowed'
              }
              ${pipelineStatus === 'standby' && canLaunch ? 'animate-pulse-glow' : ''}
            `}
          >
            <Rocket className={`w-4 h-4 ${canLaunch ? 'group-hover:rotate-12 transition-transform' : ''}`} />
            {pipelineStatus === 'complete' ? 'RE-LAUNCH' : 'LAUNCH MIGRATION'}
          </button>
        )}
      </div>
    </header>
  );
};
