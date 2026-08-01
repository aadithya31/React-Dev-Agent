import React, { useState, useCallback } from 'react';
import { Header } from './components/Header';
import { AgentRadar } from './components/AgentRadar';
import { HUDFeed } from './components/HUDFeed';
import { TerminalLog } from './components/TerminalLog';
import { OutputDrawer } from './components/OutputDrawer';
import { InputModal } from './components/InputModal';
import { useMigrationStream } from './hooks/useMigrationStream';

const Dashboard: React.FC = () => {
  const [showInput, setShowInput] = useState(false);
  const {
    logs,
    agents,
    generatedFiles,
    pipelineStatus,
    isStreaming,
    eventCount,
    startMigration,
    stopStream,
  } = useMigrationStream();

  const handleLaunch = useCallback(() => {
    setShowInput(true);
  }, []);

  const handleSubmit = useCallback(
    (html: string, md: string) => {
      setShowInput(false);
      startMigration(html, md);
    },
    [startMigration]
  );

  return (
    <div className="h-screen w-screen flex flex-col overflow-hidden relative">
      {/* Starfield background */}
      <div className="starfield" />

      {/* Grid background */}
      <div className="fixed inset-0 grid-bg pointer-events-none z-0" />

      {/* Scan line effect */}
      <div className="fixed inset-0 pointer-events-none z-[1] overflow-hidden opacity-30">
        <div className="w-full h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent animate-scan-line" />
      </div>

      {/* Header */}
      <div className="relative z-10 shrink-0">
        <Header
          pipelineStatus={pipelineStatus}
          isStreaming={isStreaming}
          eventCount={eventCount}
          onLaunch={handleLaunch}
          onStop={stopStream}
          canLaunch={!isStreaming}
        />
      </div>

      {/* Main Content: 3-column layout */}
      <div className="flex-1 flex overflow-hidden relative z-10">
        {/* Left Panel: Agent Telemetry */}
        <aside className="w-72 shrink-0 p-4 overflow-y-auto">
          <AgentRadar agents={agents} />
        </aside>

        {/* Center: HUD Feed */}
        <main className="flex-1 p-4 pl-0 overflow-hidden flex flex-col">
          <HUDFeed logs={logs} />
        </main>

        {/* Right Panel: Terminal Log */}
        <aside className="w-[420px] shrink-0 p-4 pl-0 overflow-hidden flex flex-col">
          <TerminalLog logs={logs} />
        </aside>
      </div>

      {/* Bottom: Output Drawer */}
      <div className="relative z-10 shrink-0">
        <OutputDrawer
          files={generatedFiles}
          isComplete={pipelineStatus === 'complete'}
        />
      </div>

      {/* Input Modal */}
      <InputModal
        isOpen={showInput}
        onSubmit={handleSubmit}
        onClose={() => setShowInput(false)}
      />
    </div>
  );
};

export default Dashboard;
