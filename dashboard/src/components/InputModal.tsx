import React, { useState } from 'react';
import { Upload, FileText, Code2, Sparkles } from 'lucide-react';

interface InputModalProps {
  isOpen: boolean;
  onSubmit: (html: string, md: string) => void;
  onClose: () => void;
}

export const InputModal: React.FC<InputModalProps> = ({ isOpen, onSubmit, onClose }) => {
  const [htmlContent, setHtmlContent] = useState('');
  const [mdContent, setMdContent] = useState('');
  const [isLoadingExample, setIsLoadingExample] = useState(false);

  const loadExample = async () => {
    setIsLoadingExample(true);
    try {
      const res = await fetch('/api/examples');
      const data = await res.json();
      setHtmlContent(data.html || '');
      setMdContent(data.md || '');
    } catch {
      // Fallback
      setHtmlContent('<div>\n  <h1>Hello World</h1>\n</div>');
      setMdContent('# Hello World\nA simple component.');
    }
    setIsLoadingExample(false);
  };

  const handleFileUpload = (
    e: React.ChangeEvent<HTMLInputElement>,
    setter: React.Dispatch<React.SetStateAction<string>>
  ) => {
    const file = e.target.files?.[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = (ev) => setter(ev.target?.result as string || '');
      reader.readAsText(file);
    }
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
      <div className="glass-panel glow-cyan w-full max-w-4xl mx-4 animate-fade-in-up max-h-[85vh] flex flex-col">
        {/* Modal Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-cyan-500/10">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-cyan-500 to-violet-600 flex items-center justify-center">
              <Upload className="w-4 h-4 text-white" />
            </div>
            <div>
              <h2 className="font-display text-sm tracking-widest text-white">
                MISSION PAYLOAD
              </h2>
              <p className="font-mono text-[10px] text-slate-500">
                Supply HTML and optional Markdown context for migration
              </p>
            </div>
          </div>
          <button
            onClick={loadExample}
            disabled={isLoadingExample}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/10 border border-amber-500/20 text-amber-400 font-mono text-[10px] hover:bg-amber-500/20 transition-colors cursor-pointer"
          >
            <Sparkles className="w-3 h-3" />
            {isLoadingExample ? 'LOADING...' : 'LOAD EXAMPLE'}
          </button>
        </div>

        {/* Two-column editor */}
        <div className="flex-1 grid grid-cols-2 gap-4 p-6 overflow-hidden">
          {/* HTML input */}
          <div className="flex flex-col">
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <Code2 className="w-3.5 h-3.5 text-cyan-400" />
                <label className="font-display text-[10px] tracking-[0.2em] text-cyan-400 uppercase">
                  HTML Source *
                </label>
              </div>
              <label className="flex items-center gap-1 px-2 py-0.5 rounded text-[9px] font-mono text-slate-600 hover:text-cyan-400 hover:bg-cyan-500/10 transition-colors cursor-pointer">
                <Upload className="w-2.5 h-2.5" />
                UPLOAD
                <input
                  type="file"
                  accept=".html,.htm"
                  className="hidden"
                  onChange={(e) => handleFileUpload(e, setHtmlContent)}
                />
              </label>
            </div>
            <textarea
              value={htmlContent}
              onChange={(e) => setHtmlContent(e.target.value)}
              placeholder="Paste legacy HTML here..."
              className="flex-1 w-full bg-slate-900/80 border border-cyan-500/15 rounded-lg p-3 font-mono text-[11px] text-slate-300 resize-none focus:outline-none focus:border-cyan-500/40 focus:ring-1 focus:ring-cyan-500/20 placeholder:text-slate-700 min-h-[200px]"
              spellCheck={false}
            />
          </div>

          {/* MD input */}
          <div className="flex flex-col">
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <FileText className="w-3.5 h-3.5 text-emerald-400" />
                <label className="font-display text-[10px] tracking-[0.2em] text-emerald-400 uppercase">
                  Markdown Context
                </label>
              </div>
              <label className="flex items-center gap-1 px-2 py-0.5 rounded text-[9px] font-mono text-slate-600 hover:text-emerald-400 hover:bg-emerald-500/10 transition-colors cursor-pointer">
                <Upload className="w-2.5 h-2.5" />
                UPLOAD
                <input
                  type="file"
                  accept=".md,.markdown,.txt"
                  className="hidden"
                  onChange={(e) => handleFileUpload(e, setMdContent)}
                />
              </label>
            </div>
            <textarea
              value={mdContent}
              onChange={(e) => setMdContent(e.target.value)}
              placeholder="Paste companion Markdown docs here (optional)..."
              className="flex-1 w-full bg-slate-900/80 border border-emerald-500/15 rounded-lg p-3 font-mono text-[11px] text-slate-300 resize-none focus:outline-none focus:border-emerald-500/40 focus:ring-1 focus:ring-emerald-500/20 placeholder:text-slate-700 min-h-[200px]"
              spellCheck={false}
            />
          </div>
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between px-6 py-4 border-t border-slate-800/50">
          <div className="font-mono text-[10px] text-slate-600">
            HTML: {htmlContent.length.toLocaleString()} chars | MD: {mdContent.length.toLocaleString()} chars
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={onClose}
              className="px-4 py-2 rounded-lg border border-slate-700 text-slate-500 font-display text-[11px] tracking-widest hover:bg-slate-800/50 transition-colors cursor-pointer"
            >
              CANCEL
            </button>
            <button
              onClick={() => onSubmit(htmlContent, mdContent)}
              disabled={!htmlContent.trim()}
              className={`px-5 py-2 rounded-lg font-display text-[11px] tracking-widest transition-all cursor-pointer ${
                htmlContent.trim()
                  ? 'bg-gradient-to-r from-cyan-600 to-violet-600 text-white shadow-lg shadow-cyan-500/20 hover:shadow-cyan-500/40'
                  : 'bg-slate-800 text-slate-600 cursor-not-allowed'
              }`}
            >
              INITIATE MIGRATION
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
