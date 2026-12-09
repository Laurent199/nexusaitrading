import AssistantWidget from "./AssistantWidget";
import Sidebar from "./Sidebar";
import Topbar from "./Topbar";

export default function TerminalShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-screen overflow-hidden">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar />
        <main className="flex-1 overflow-y-auto p-4">{children}</main>
      </div>
      <AssistantWidget />
    </div>
  );
}
