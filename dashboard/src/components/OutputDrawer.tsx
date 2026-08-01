import React, { useState } from 'react';
import {
  ChevronUp,
  ChevronDown,
  FileCode2,
  Download,
  Copy,
  Check,
  Package,
} from 'lucide-react';
import type { GeneratedFile } from '../types';

interface OutputDrawerProps {
  files: GeneratedFile[];
  isComplete: boolean;
}

export const OutputDrawer: React.FC<OutputDrawerProps> = ({ files, isComplete }) => {
  const [isExpanded, setIsExpanded] = useState(false);
  const [selectedFile, setSelectedFile] = useState<number>(0);
  const [copied, setCopied] = useState(false);

  if (files.length === 0 && !isComplete) return null;

  const handleCopy = async () => {
    if (files[selectedFile]) {
      await navigator.clipboard.writeText(files[selectedFile].content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const handleDownloadAll = () => {
    const allContent = files
      .map((f) => `// ═══ ${f.file_path} ═══\n\n${f.content}`)
      .join('\n\n');
    const blob = new Blob([allContent], { type: 'text/typescript' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'react-components.tsx';
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div
      className={`glass-panel glow-violet border-t border-violet-500/20 transition-all duration-500 ease-in-out ${
        isExpanded ? 'h-[45vh]' : 'h-12'
      }`}
      style={{ borderRadius: 0, borderBottom: 'none', borderLeft: 'none', borderRight: 'none' }}
    >
      {/* Drawer toggle bar */}
      <button
        onClick={() => setIsExpanded(!isExpanded)}
        className="w-full flex items-center justify-between px-6 py-3 cursor-pointer hover:bg-violet-500/5 transition-colors"
      >
        <div className="flex items-center gap-3">
          <Package className="w-4 h-4 text-violet-400" />
          <span className="font-display text-[11px] tracking-[0.2em] text-violet-400 uppercase">
            Generated Components
          </span>
          <span className="font-mono text-[10px] text-slate-500 bg-slate-800 px-2 py-0.5 rounded">
            {files.length} files
          </span>
        </div>
        <div className="flex items-center gap-3">
          {files.length > 0 && (
            <button
              onClick={(e) => {
                e.stopPropagation();
                handleDownloadAll();
              }}
              className="flex items-center gap-1.5 px-3 py-1 rounded bg-violet-500/10 border border-violet-500/20 text-violet-400 font-mono text-[10px] hover:bg-violet-500/20 transition-colors cursor-pointer"
            >
              <Download className="w-3 h-3" />
              DOWNLOAD ALL
            </button>
          )}
          {isExpanded ? (
            <ChevronDown className="w-4 h-4 text-slate-500" />
          ) : (
            <ChevronUp className="w-4 h-4 text-slate-500" />
          )}
        </div>
      </button>

      {/* Expanded content */}
      {isExpanded && (
        <div className="flex h-[calc(100%-48px)] border-t border-slate-800/50">
          {/* File tabs sidebar */}
          <div className="w-56 border-r border-slate-800/50 overflow-y-auto p-2 shrink-0">
            {files.map((file, idx) => (
              <button
                key={idx}
                onClick={() => setSelectedFile(idx)}
                className={`w-full flex items-center gap-2 px-3 py-2 rounded-lg text-left transition-all mb-1 cursor-pointer ${
                  selectedFile === idx
                    ? 'bg-violet-500/15 border border-violet-500/30 text-violet-300'
                    : 'hover:bg-slate-800/50 text-slate-500 border border-transparent'
                }`}
              >
                <FileCode2 className="w-3.5 h-3.5 shrink-0" />
                <div className="min-w-0">
                  <p className="font-mono text-[11px] truncate">{file.file_name}</p>
                  <p className="font-mono text-[9px] text-slate-600">{file.line_count} lines</p>
                </div>
              </button>
            ))}
          </div>

          {/* Code preview */}
          <div className="flex-1 overflow-hidden flex flex-col">
            {/* Code header */}
            <div className="flex items-center justify-between px-4 py-2 border-b border-slate-800/50 shrink-0">
              <span className="font-mono text-[11px] text-slate-400">
                {files[selectedFile]?.file_path || '—'}
              </span>
              <button
                onClick={handleCopy}
                className="flex items-center gap-1 px-2 py-1 rounded text-[10px] font-mono text-slate-500 hover:text-violet-400 hover:bg-violet-500/10 transition-colors cursor-pointer"
              >
                {copied ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                {copied ? 'COPIED' : 'COPY'}
              </button>
            </div>

            {/* Code content */}
            <div className="flex-1 overflow-auto p-4">
              <pre className="font-mono text-[11px] leading-relaxed">
                {files[selectedFile]?.content.split('\n').map((line, lineIdx) => (
                  <div key={lineIdx} className="flex hover:bg-white/[0.02] -mx-2 px-2 rounded">
                    <span className="w-8 text-right text-slate-700 select-none pr-3 shrink-0">
                      {lineIdx + 1}
                    </span>
                    <span className="text-slate-300 whitespace-pre">
                      {colorizeCode(line)}
                    </span>
                  </div>
                )) || (
                  <span className="text-slate-600">No file selected</span>
                )}
              </pre>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

/** Basic syntax highlighting for TSX code */
function colorizeCode(line: string): React.ReactNode {
  // Simple keyword highlighting
  const parts: React.ReactNode[] = [];
  let remaining = line;
  let key = 0;

  const patterns: [RegExp, string][] = [
    [/^(import|export|from|const|return|function)\b/, 'text-violet-400'],
    [/\b(React|useState|FC)\b/g, 'text-cyan-400'],
    [/(interface|type)\b/, 'text-amber-400'],
    [/'[^']*'|"[^"]*"/g, 'text-emerald-400'],
    [/\/\/.*/g, 'text-slate-600'],
    [/className=/g, 'text-amber-300'],
  ];

  // Very simple: just apply first matching pattern
  for (const [pattern, color] of patterns) {
    if (pattern.test(remaining)) {
      const replaced = remaining.replace(pattern, (match) => `%%${color}%%${match}%%END%%`);
      if (replaced !== remaining) {
        remaining = replaced;
      }
    }
  }

  // Parse the marked-up string
  const segments = remaining.split(/(%%.+?%%)/);
  let currentColor = '';
  for (const seg of segments) {
    if (seg.startsWith('%%') && seg.endsWith('%%')) {
      const inner = seg.slice(2, -2);
      if (inner === 'END') {
        currentColor = '';
      } else {
        currentColor = inner;
      }
    } else if (seg) {
      parts.push(
        currentColor ? (
          <span key={key++} className={currentColor}>{seg}</span>
        ) : (
          <span key={key++}>{seg}</span>
        )
      );
    }
  }

  return parts.length > 0 ? parts : line;
}
