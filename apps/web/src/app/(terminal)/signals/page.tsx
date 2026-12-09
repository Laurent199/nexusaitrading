import SignalBoard from "@/components/signals/SignalBoard";

export default function SignalsPage() {
  return (
    <div className="space-y-4">
      <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">Signals</h1>
      <SignalBoard />
    </div>
  );
}
