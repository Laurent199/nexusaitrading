import MarketBrowser from "@/components/markets/MarketBrowser";

export default function MarketsPage() {
  return (
    <div className="space-y-4">
      <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">Markets</h1>
      <MarketBrowser />
    </div>
  );
}
