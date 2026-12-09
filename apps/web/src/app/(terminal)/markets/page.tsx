import MarketBrowser from "@/components/markets/MarketBrowser";

export default function MarketsPage() {
  return (
    <div className="space-y-4">
      <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">Markets</h1>
      <MarketBrowser />
      <p className="text-xs text-nexus-muted">
        Historical candles and tick data collection arrive with the market-data
        engine in Sprint 2.
      </p>
    </div>
  );
}
