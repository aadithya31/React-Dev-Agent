import React, { useEffect, useState } from 'react';
import { MonitorPlay } from 'lucide-react';
import type { PlaywrightScore } from '../types';

interface FidelityGaugeProps {
  score: PlaywrightScore | null;
}

export const FidelityGauge: React.FC<FidelityGaugeProps> = ({ score }) => {
  const [animatedScore, setAnimatedScore] = useState(0);

  useEffect(() => {
    if (!score) return;
    let current = 0;
    const target = score.score;
    const step = Math.max(1, Math.floor(target / 40));
    const interval = setInterval(() => {
      current += step;
      if (current >= target) {
        current = target;
        clearInterval(interval);
      }
      setAnimatedScore(current);
    }, 25);
    return () => clearInterval(interval);
  }, [score]);

  if (!score) return null;

  const radius = 52;
  const circumference = 2 * Math.PI * radius;
  const progress = (animatedScore / 100) * circumference;
  const offset = circumference - progress;

  // Color based on score
  const getColor = (s: number) => {
    if (s >= 90) return { stroke: '#06b6d4', text: 'text-cyan-400', glow: 'glow-cyan', shadow: 'rgba(6,182,212,0.4)' };
    if (s >= 70) return { stroke: '#10b981', text: 'text-emerald-400', glow: 'glow-emerald', shadow: 'rgba(16,185,129,0.4)' };
    if (s >= 40) return { stroke: '#f59e0b', text: 'text-amber-400', glow: 'glow-amber', shadow: 'rgba(245,158,11,0.4)' };
    return { stroke: '#ef4444', text: 'text-red-400', glow: '', shadow: 'rgba(239,68,68,0.4)' };
  };

  const colors = getColor(animatedScore);

  return (
    <div className={`glass-panel ${colors.glow} p-4 animate-fade-in-up`}>
      <div className="flex items-center gap-2 mb-3">
        <MonitorPlay className="w-3.5 h-3.5 text-sky-400" />
        <h3 className="font-display text-[10px] tracking-[0.2em] text-slate-400 uppercase">
          Playwright Fidelity Score
        </h3>
      </div>

      <div className="flex items-center gap-4">
        {/* Circular gauge */}
        <div className="relative w-28 h-28 shrink-0">
          <svg className="w-full h-full -rotate-90" viewBox="0 0 120 120">
            {/* Background track */}
            <circle
              cx="60" cy="60" r={radius}
              fill="none"
              stroke="rgba(148,163,184,0.08)"
              strokeWidth="8"
            />
            {/* Progress arc */}
            <circle
              cx="60" cy="60" r={radius}
              fill="none"
              stroke={colors.stroke}
              strokeWidth="8"
              strokeLinecap="round"
              strokeDasharray={circumference}
              strokeDashoffset={offset}
              style={{
                transition: 'stroke-dashoffset 0.5s ease-out',
                filter: `drop-shadow(0 0 6px ${colors.shadow})`,
              }}
            />
          </svg>
          {/* Center score */}
          <div className="absolute inset-0 flex flex-col items-center justify-center">
            <span className={`font-display text-2xl font-bold ${colors.text}`}>
              {animatedScore}
            </span>
            <span className="font-mono text-[8px] text-slate-500 tracking-widest">/100</span>
          </div>
        </div>

        {/* Breakdown */}
        <div className="flex-1 space-y-2">
          {score.breakdown && Object.entries(score.breakdown).map(([key, value]) => (
            <div key={key}>
              <div className="flex justify-between mb-0.5">
                <span className="font-mono text-[9px] text-slate-500 capitalize">
                  {key.replace(/_/g, ' ')}
                </span>
                <span className="font-mono text-[9px] text-slate-400">{value}%</span>
              </div>
              <div className="h-1 bg-slate-800 rounded-full overflow-hidden">
                <div
                  className="h-full rounded-full transition-all duration-700"
                  style={{
                    width: `${value}%`,
                    backgroundColor: colors.stroke,
                    boxShadow: `0 0 4px ${colors.shadow}`,
                  }}
                />
              </div>
            </div>
          ))}
          {score.details && (
            <p className="font-mono text-[8px] text-slate-600 mt-2 leading-relaxed">
              {score.details}
            </p>
          )}
        </div>
      </div>
    </div>
  );
};
