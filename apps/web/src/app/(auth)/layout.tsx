export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-nexus-bg p-4">
      <div className="w-full max-w-sm rounded-lg border border-nexus-border bg-nexus-panel p-8">
        <div className="mb-6 text-center">
          <div className="text-xl font-bold tracking-widest text-nexus-text">NEXUS</div>
          <div className="text-[10px] uppercase tracking-[0.2em] text-nexus-muted">
            Trading Signals
          </div>
        </div>
        {children}
      </div>
    </div>
  );
}
