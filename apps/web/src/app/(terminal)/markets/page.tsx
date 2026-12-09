import MarketBrowser from "@/components/markets/MarketBrowser";

export default function MarketsPage() {
  return (
    <div className="space-y-4">
      <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">Markets</h1>
      <MarketBrowser />
      <p className="text-xs text-nexus-muted">
        Live quotes stream from the MT5 bridge with Twelve Data as reference.
        Candles collect continuously into the historical store.
      </p>
    </div>
  );
}
