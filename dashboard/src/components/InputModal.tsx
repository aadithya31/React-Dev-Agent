import React, { useState } from 'react';
import { Upload, Sparkles, Plus, Trash2, FileArchive, Cpu, Zap } from 'lucide-react';
import type { FilePair, LLMProvider } from '../types';

interface InputModalProps {
  isOpen: boolean;
  onSubmit: (payload: { pairs: FilePair[], zipData: string, globalComment: string, llmProvider: LLMProvider }) => void;
  onClose: () => void;
}

export const InputModal: React.FC<InputModalProps> = ({ isOpen, onSubmit, onClose }) => {
  const [activeTab, setActiveTab] = useState<'pairs' | 'zip'>('pairs');
  
  const [pairs, setPairs] = useState<FilePair[]>([{ html_content: '', md_content: '', comment: '' }]);
  const [zipData, setZipData] = useState<string>('');
  const [zipName, setZipName] = useState<string>('');
  const [globalComment, setGlobalComment] = useState('');
  const [llmProvider, setLlmProvider] = useState<LLMProvider>('gemini');
  
  const [isLoadingExample, setIsLoadingExample] = useState(false);

  const loadExample = async () => {
    setIsLoadingExample(true);
    setActiveTab('pairs');
    try {
      const res = await fetch('/api/examples');
      const data = await res.json();
      setPairs([{ html_content: data.html || '', md_content: data.md || '', comment: '' }]);
    } catch {
      setPairs([{
        html_content: '<div>\n  <h1>Hello World</h1>\n</div>',
        md_content: '# Hello World\nA simple component.',
        comment: ''
      }]);
    }
    setIsLoadingExample(false);
  };

  const handleFileUpload = (
    e: React.ChangeEvent<HTMLInputElement>,
    setter: (content: string) => void,
    asBase64: boolean = false
  ) => {
    const file = e.target.files?.[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = (ev) => {
        let result = ev.target?.result as string || '';
        if (asBase64) {
          // result looks like data:application/zip;base64,...
          const base64Str = result.split(',')[1] || '';
          setter(base64Str);
        } else {
          setter(result);
        }
      };
      if (asBase64) {
        reader.readAsDataURL(file);
      } else {
        reader.readAsText(file);
      }
    }
  };

  const updatePair = (index: number, field: keyof FilePair, value: string) => {
    const newPairs = [...pairs];
    newPairs[index] = { ...newPairs[index], [field]: value };
    setPairs(newPairs);
  };

  const addPair = () => {
    setPairs([...pairs, { html_content: '', md_content: '', comment: '' }]);
  };

  const removePair = (index: number) => {
    setPairs(pairs.filter((_, i) => i !== index));
  };

  const handleZipUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      setZipName(file.name);
      handleFileUpload(e, setZipData, true);
    }
  };

  if (!isOpen) return null;

  const canSubmit = activeTab === 'pairs' 
    ? pairs.some(p => p.html_content.trim() !== '')
    : zipData !== '';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
      <div className="glass-panel glow-cyan w-full max-w-5xl mx-4 animate-fade-in-up max-h-[90vh] flex flex-col">
        {/* Modal Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-cyan-500/10 shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-cyan-500 to-violet-600 flex items-center justify-center">
              <Upload className="w-4 h-4 text-white" />
            </div>
            <div>
              <h2 className="font-display text-sm tracking-widest text-white">
                MISSION PAYLOAD
              </h2>
              <p className="font-mono text-[10px] text-slate-500">
                Supply HTML/MD pairs or a ZIP file for migration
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

        {/* Tabs */}
        <div className="flex border-b border-cyan-500/10 px-6 pt-2 shrink-0 gap-4">
          <button 
            className={`pb-2 px-2 font-display text-[11px] tracking-widest transition-colors ${activeTab === 'pairs' ? 'text-cyan-400 border-b-2 border-cyan-400' : 'text-slate-500 hover:text-slate-300'}`}
            onClick={() => setActiveTab('pairs')}
          >
            INDIVIDUAL PAIRS
          </button>
          <button 
            className={`pb-2 px-2 font-display text-[11px] tracking-widest transition-colors ${activeTab === 'zip' ? 'text-cyan-400 border-b-2 border-cyan-400' : 'text-slate-500 hover:text-slate-300'}`}
            onClick={() => setActiveTab('zip')}
          >
            ZIP UPLOAD
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-6 flex flex-col">
          
          {/* Active Tab Content */}
          {activeTab === 'pairs' && (
            <div className="space-y-6">
              {pairs.map((pair, index) => (
                <div key={index} className="bg-slate-900/50 border border-cyan-500/20 rounded-xl p-4 relative">
                  {pairs.length > 1 && (
                    <button 
                      onClick={() => removePair(index)}
                      className="absolute top-2 right-2 p-1.5 text-slate-500 hover:text-red-400 hover:bg-red-400/10 rounded transition-colors"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  )}
                  <h3 className="font-display text-[10px] tracking-[0.2em] text-cyan-500 mb-3">PAIR #{index + 1}</h3>
                  <div className="grid grid-cols-2 gap-4">
                    <div className="flex flex-col">
                      <div className="flex items-center justify-between mb-2">
                        <label className="font-display text-[10px] tracking-[0.2em] text-cyan-400 uppercase">HTML Source *</label>
                        <label className="flex items-center gap-1 px-2 py-0.5 rounded text-[9px] font-mono text-slate-600 hover:text-cyan-400 hover:bg-cyan-500/10 transition-colors cursor-pointer">
                          <Upload className="w-2.5 h-2.5" /> UPLOAD
                          <input type="file" accept=".html,.htm" className="hidden" onChange={(e) => handleFileUpload(e, (c) => updatePair(index, 'html_content', c))} />
                        </label>
                      </div>
                      <textarea
                        value={pair.html_content}
                        onChange={(e) => updatePair(index, 'html_content', e.target.value)}
                        placeholder="Paste legacy HTML here..."
                        className="flex-1 w-full bg-slate-950 border border-cyan-500/15 rounded-lg p-3 font-mono text-[11px] text-slate-300 resize-none h-[150px] focus:border-cyan-500/40 focus:ring-1 focus:ring-cyan-500/20"
                        spellCheck={false}
                      />
                    </div>
                    <div className="flex flex-col">
                      <div className="flex items-center justify-between mb-2">
                        <label className="font-display text-[10px] tracking-[0.2em] text-emerald-400 uppercase">MD Context</label>
                        <label className="flex items-center gap-1 px-2 py-0.5 rounded text-[9px] font-mono text-slate-600 hover:text-emerald-400 hover:bg-emerald-500/10 transition-colors cursor-pointer">
                          <Upload className="w-2.5 h-2.5" /> UPLOAD
                          <input type="file" accept=".md,.markdown,.txt" className="hidden" onChange={(e) => handleFileUpload(e, (c) => updatePair(index, 'md_content', c))} />
                        </label>
                      </div>
                      <textarea
                        value={pair.md_content}
                        onChange={(e) => updatePair(index, 'md_content', e.target.value)}
                        placeholder="Paste companion Markdown docs here..."
                        className="flex-1 w-full bg-slate-950 border border-emerald-500/15 rounded-lg p-3 font-mono text-[11px] text-slate-300 resize-none h-[150px] focus:border-emerald-500/40 focus:ring-1 focus:ring-emerald-500/20"
                        spellCheck={false}
                      />
                    </div>
                  </div>
                  <div className="mt-3">
                    <label className="block font-display text-[10px] tracking-[0.2em] text-violet-400 uppercase mb-2">Page Comment</label>
                    <input
                      type="text"
                      value={pair.comment}
                      onChange={(e) => updatePair(index, 'comment', e.target.value)}
                      placeholder="Add specific instructions for this page..."
                      className="w-full bg-slate-950 border border-violet-500/15 rounded-lg px-3 py-2 font-mono text-[11px] text-slate-300 focus:border-violet-500/40 focus:ring-1 focus:ring-violet-500/20"
                    />
                  </div>
                </div>
              ))}
              <button 
                onClick={addPair}
                className="w-full py-3 border border-dashed border-slate-700 rounded-xl text-slate-500 flex items-center justify-center gap-2 hover:bg-slate-800/50 hover:text-cyan-400 transition-colors font-display text-[10px] tracking-widest"
              >
                <Plus className="w-3.5 h-3.5" /> ADD ANOTHER PAIR
              </button>
            </div>
          )}

          {activeTab === 'zip' && (
            <div className="flex-1 flex flex-col items-center justify-center border-2 border-dashed border-cyan-500/30 rounded-xl p-12 bg-slate-900/30 hover:bg-slate-900/50 transition-colors">
              <FileArchive className="w-12 h-12 text-cyan-500 mb-4 opacity-70" />
              <p className="text-slate-300 font-display text-sm tracking-widest mb-2">UPLOAD ZIP ARCHIVE</p>
              <p className="text-slate-500 font-mono text-[11px] text-center max-w-md mb-6">
                Archive should contain HTML files and optional matching Markdown files. 
              </p>
              <label className="px-6 py-2.5 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 font-display text-[11px] tracking-widest hover:bg-cyan-500/20 transition-colors cursor-pointer flex items-center gap-2">
                <Upload className="w-4 h-4" />
                {zipName ? 'REPLACE FILE' : 'SELECT ZIP FILE'}
                <input type="file" accept=".zip" className="hidden" onChange={handleZipUpload} />
              </label>
              {zipName && (
                <div className="mt-4 px-4 py-2 bg-emerald-500/10 border border-emerald-500/30 rounded text-emerald-400 font-mono text-[11px]">
                  Loaded: {zipName}
                </div>
              )}
            </div>
          )}

          {/* LLM Provider Selector */}
          <div className="shrink-0 pt-4 border-t border-slate-800">
            <div className="flex items-center gap-2 mb-3">
              <Cpu className="w-3.5 h-3.5 text-violet-400" />
              <label className="font-display text-[10px] tracking-[0.2em] text-violet-400 uppercase">LLM Provider</label>
            </div>
            <div className="grid grid-cols-2 gap-3">
              {/* Gemini Option */}
              <button
                type="button"
                onClick={() => setLlmProvider('gemini')}
                className={`relative flex items-start gap-3 p-3.5 rounded-xl border transition-all duration-200 cursor-pointer text-left ${
                  llmProvider === 'gemini'
                    ? 'bg-blue-500/10 border-blue-500/40 shadow-lg shadow-blue-500/10'
                    : 'bg-slate-900/50 border-slate-700/50 hover:bg-slate-900/80 hover:border-slate-600'
                }`}
              >
                {llmProvider === 'gemini' && (
                  <div className="absolute top-2 right-2 w-2 h-2 rounded-full bg-blue-400 animate-pulse" />
                )}
                <div className={`mt-0.5 w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${
                  llmProvider === 'gemini'
                    ? 'bg-gradient-to-br from-blue-500 to-indigo-600'
                    : 'bg-slate-800'
                }`}>
                  <Sparkles className={`w-4 h-4 ${llmProvider === 'gemini' ? 'text-white' : 'text-slate-500'}`} />
                </div>
                <div className="flex-1 min-w-0">
                  <div className={`font-display text-[11px] tracking-widest ${
                    llmProvider === 'gemini' ? 'text-blue-300' : 'text-slate-400'
                  }`}>GEMINI API</div>
                  <div className="font-mono text-[9px] text-slate-500 mt-0.5">Google Gemini 2.0 Flash</div>
                </div>
              </button>

              {/* NVIDIA Option */}
              <button
                type="button"
                onClick={() => setLlmProvider('nvidia')}
                className={`relative flex items-start gap-3 p-3.5 rounded-xl border transition-all duration-200 cursor-pointer text-left ${
                  llmProvider === 'nvidia'
                    ? 'bg-emerald-500/10 border-emerald-500/40 shadow-lg shadow-emerald-500/10'
                    : 'bg-slate-900/50 border-slate-700/50 hover:bg-slate-900/80 hover:border-slate-600'
                }`}
              >
                {llmProvider === 'nvidia' && (
                  <div className="absolute top-2 right-2 w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                )}
                <div className={`mt-0.5 w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${
                  llmProvider === 'nvidia'
                    ? 'bg-gradient-to-br from-emerald-500 to-green-600'
                    : 'bg-slate-800'
                }`}>
                  <Zap className={`w-4 h-4 ${llmProvider === 'nvidia' ? 'text-white' : 'text-slate-500'}`} />
                </div>
                <div className="flex-1 min-w-0">
                  <div className={`font-display text-[11px] tracking-widest ${
                    llmProvider === 'nvidia' ? 'text-emerald-300' : 'text-slate-400'
                  }`}>NVIDIA API</div>
                  <div className="font-mono text-[9px] text-slate-500 mt-0.5">DeepSeek V4 Pro via NIM</div>
                </div>
              </button>
            </div>
          </div>

          {/* Global Context */}
          <div className="mt-auto shrink-0 pt-4 border-t border-slate-800">
            <div className="flex items-center gap-2 mb-2">
              <Sparkles className="w-3.5 h-3.5 text-amber-400" />
              <label className="font-display text-[10px] tracking-[0.2em] text-amber-400 uppercase">Global Context</label>
            </div>
            <textarea
              value={globalComment}
              onChange={(e) => setGlobalComment(e.target.value)}
              placeholder="Add global context or instructions for the entire React project..."
              className="w-full bg-slate-900/80 border border-amber-500/20 rounded-lg p-3 font-mono text-[11px] text-slate-300 resize-none h-[80px] focus:border-amber-500/40 focus:ring-1 focus:ring-amber-500/20"
            />
          </div>
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between px-6 py-4 border-t border-slate-800/50 shrink-0">
          <div className="font-mono text-[10px] text-slate-600">
            {activeTab === 'pairs' ? `${pairs.length} pair(s) configured` : (zipName ? `Archive ready` : 'Awaiting archive')}
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={onClose}
              className="px-4 py-2 rounded-lg border border-slate-700 text-slate-500 font-display text-[11px] tracking-widest hover:bg-slate-800/50 transition-colors cursor-pointer"
            >
              CANCEL
            </button>
            <button
              onClick={() => onSubmit({ pairs, zipData, globalComment, llmProvider })}
              disabled={!canSubmit}
              className={`px-5 py-2 rounded-lg font-display text-[11px] tracking-widest transition-all cursor-pointer ${
                canSubmit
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
