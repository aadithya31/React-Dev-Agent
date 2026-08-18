import React, { useState } from 'react';
import { FlaskConical, X, ExternalLink, Award, Sparkles, Code2, Target } from 'lucide-react';
import type { LangfuseEvalResult } from '../types';

interface LangfuseReportProps {
  evalResult: LangfuseEvalResult | null;
  isVisible: boolean;
}

const DIMENSIONS: {
  key: keyof Pick<LangfuseEvalResult, 'semantic_fidelity' | 'code_cleanliness' | 'requirement_alignment'>;
  label: string;
  icon: React.ReactNode;
  color: string;
  barColor: string;
}[] = [
  {
    key: 'semantic_fidelity',
    label: 'Semantic Fidelity',
    icon: <Target className="w-3.5 h-3.5" />,
    color: 'text-cyan-400',
    barColor: 'bg-cyan-400',
  },
  {
    key: 'code_cleanliness',
    label: 'Code Cleanliness',
    icon: <Code2 className="w-3.5 h-3.5" />,
    color: 'text-emerald-400',
    barColor: 'bg-emerald-400',
  },
  {
    key: 'requirement_alignment',
    label: 'Requirement Alignment',
    icon: <Sparkles className="w-3.5 h-3.5" />,
    color: 'text-violet-400',
    barColor: 'bg-violet-400',
  },
];

export const LangfuseReport: React.FC<LangfuseReportProps> = ({ evalResult, isVisible }) => {
  const [isDismissed, setIsDismissed] = useState(false);

  if (!evalResult || !isVisible || isDismissed || evalResult.overall === 0) return null;

  const overallColor = evalResult.overall >= 70 ? 'text-emerald-400' :
                        evalResult.overall >= 40 ? 'text-amber-400' : 'text-red-400';

  const traceUrl = evalResult.trace_url || evalResult.run_url;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
      <div className="glass-panel glow-fuchsia w-full max-w-lg mx-4 animate-fade-in-up">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-fuchsia-500/10">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-fuchsia-500 to-violet-600 flex items-center justify-center">
              <FlaskConical className="w-4 h-4 text-white" />
            </div>
            <div>
              <h2 className="font-display text-sm tracking-widest text-white">
                MISSION DEBRIEF
              </h2>
              <p className="font-mono text-[9px] text-slate-500">
                Langfuse LLM-as-a-Judge Evaluation Report
              </p>
            </div>
          </div>
          <button
            onClick={() => setIsDismissed(true)}
            className="p-1.5 rounded-lg hover:bg-slate-800/50 text-slate-500 hover:text-white transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Overall Score Hero */}
        <div className="px-5 py-5 flex items-center justify-center border-b border-slate-800/50">
          <div className="text-center">
            <div className="flex items-center justify-center gap-2 mb-1">
              <Award className={`w-5 h-5 ${overallColor}`} />
              <span className="font-display text-[10px] tracking-[0.2em] text-slate-400 uppercase">
                Overall Score
              </span>
            </div>
            <span className={`font-display text-5xl font-bold ${overallColor}`}>
              {Math.round(evalResult.overall)}
            </span>
            <span className="font-mono text-sm text-slate-600 ml-1">/100</span>
          </div>
        </div>

        {/* Dimension Bars */}
        <div className="px-5 py-4 space-y-3">
          {DIMENSIONS.map((dim) => {
            const value = evalResult[dim.key];
            return (
              <div key={dim.key}>
                <div className="flex items-center justify-between mb-1.5">
                  <div className="flex items-center gap-2">
                    <span className={dim.color}>{dim.icon}</span>
                    <span className="font-mono text-[10px] text-slate-400">
                      {dim.label}
                    </span>
                  </div>
                  <span className={`font-mono text-[11px] font-medium ${dim.color}`}>
                    {Math.round(value)}
                  </span>
                </div>
                <div className="h-2 bg-slate-800 rounded-full overflow-hidden">
                  <div
                    className={`h-full rounded-full ${dim.barColor} transition-all duration-1000 ease-out`}
                    style={{
                      width: `${value}%`,
                      boxShadow: `0 0 8px ${dim.barColor === 'bg-cyan-400' ? 'rgba(6,182,212,0.4)' : dim.barColor === 'bg-emerald-400' ? 'rgba(16,185,129,0.4)' : 'rgba(139,92,246,0.4)'}`,
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>

        {/* Summary */}
        {evalResult.summary && (
          <div className="px-5 py-3 border-t border-slate-800/50">
            <p className="font-mono text-[10px] text-slate-400 leading-relaxed">
              {evalResult.summary}
            </p>
          </div>
        )}

        {/* Footer */}
        <div className="flex items-center justify-between px-5 py-3 border-t border-slate-800/50">
          {traceUrl ? (
            <a
              href={traceUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center gap-1.5 font-mono text-[9px] text-fuchsia-400 hover:text-fuchsia-300 transition-colors"
            >
              <ExternalLink className="w-3 h-3" />
              View in Langfuse
            </a>
          ) : (
            <span className="font-mono text-[9px] text-slate-600">
              Langfuse traces not available
            </span>
          )}
          <button
            onClick={() => setIsDismissed(true)}
            className="px-3 py-1.5 rounded-lg bg-fuchsia-500/10 border border-fuchsia-500/20 text-fuchsia-400 font-display text-[10px] tracking-widest hover:bg-fuchsia-500/20 transition-colors cursor-pointer"
          >
            DISMISS
          </button>
        </div>
      </div>
    </div>
  );
};
