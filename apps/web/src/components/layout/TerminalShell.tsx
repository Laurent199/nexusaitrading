import AssistantWidget from "./AssistantWidget";
import MobileNav from "./MobileNav";
import Sidebar from "./Sidebar";
import Topbar from "./Topbar";

export default function TerminalShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative flex h-dvh min-h-0 overflow-hidden">
      {/* ambient background — same treatment as the auth screen */}
      <div className="auth-breathe pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_15%_0%,rgba(99,102,241,0.14),transparent_55%),radial-gradient(ellipse_at_90%_100%,rgba(168,85,247,0.12),transparent_55%),radial-gradient(ellipse_at_55%_45%,rgba(34,211,238,0.05),transparent_60%)]" />
      <div
        className="pointer-events-none absolute inset-0 opacity-[0.05]"
        style={{
          backgroundImage:
            "linear-gradient(rgba(148,163,184,0.5) 1px, transparent 1px), linear-gradient(90deg, rgba(148,163,184,0.5) 1px, transparent 1px)",
          backgroundSize: "48px 48px",
        }}
      />
      <div className="relative flex min-h-0 min-w-0 flex-1">
        <Sidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar />
          <main className="page-enter min-h-0 flex-1 overflow-x-hidden overflow-y-auto p-3 pb-[calc(5rem+env(safe-area-inset-bottom))] sm:p-4 md:pb-4">
            {children}
          </main>
        </div>
      </div>
      <AssistantWidget />
      <MobileNav />
    </div>
  );
}
