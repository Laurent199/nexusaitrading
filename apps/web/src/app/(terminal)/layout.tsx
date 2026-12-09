import TerminalShell from "@/components/layout/TerminalShell";

export default function TerminalLayout({ children }: { children: React.ReactNode }) {
  return <TerminalShell>{children}</TerminalShell>;
}
