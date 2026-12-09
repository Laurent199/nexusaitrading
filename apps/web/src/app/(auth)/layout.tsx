export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-nexus-bg p-4">
      <div className="w-full max-w-sm rounded-lg border border-nexus-border bg-nexus-panel p-8">
        <div className="mb-6 flex justify-center">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/logo.webp" alt="NEXUS Trading Signals" className="h-14 w-auto" />
        </div>
        {children}
      </div>
    </div>
  );
}
