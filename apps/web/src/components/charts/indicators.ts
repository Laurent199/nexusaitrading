export interface Ohlc {
  time: number; // unix seconds
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface BandPoint {
  time: number;
  value: number;
}

export interface SrZone {
  top: number;
  bottom: number;
  price: number;
  kind: "support" | "resistance" | "both";
  touches: number;
}

export function ema(values: number[], period: number): (number | null)[] {
  const k = 2 / (period + 1);
  const out: (number | null)[] = new Array(values.length).fill(null);
  if (values.length < period) return out;
  let prev = values.slice(0, period).reduce((a, b) => a + b, 0) / period;
  out[period - 1] = prev;
  for (let i = period; i < values.length; i++) {
    prev = values[i] * k + prev * (1 - k);
    out[i] = prev;
  }
  return out;
}

export function rsi(closes: number[], period = 14): (number | null)[] {
  const out: (number | null)[] = new Array(closes.length).fill(null);
  if (closes.length <= period) return out;
  let gain = 0;
  let loss = 0;
  for (let i = 1; i <= period; i++) {
    const d = closes[i] - closes[i - 1];
    if (d >= 0) gain += d;
    else loss -= d;
  }
  let avgGain = gain / period;
  let avgLoss = loss / period;
  out[period] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
  for (let i = period + 1; i < closes.length; i++) {
    const d = closes[i] - closes[i - 1];
    avgGain = (avgGain * (period - 1) + Math.max(d, 0)) / period;
    avgLoss = (avgLoss * (period - 1) + Math.max(-d, 0)) / period;
    out[i] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
  }
  return out;
}

export function bollinger(
  closes: number[],
  period = 20,
  mult = 2,
): { upper: (number | null)[]; mid: (number | null)[]; lower: (number | null)[] } {
  const upper: (number | null)[] = new Array(closes.length).fill(null);
  const mid: (number | null)[] = new Array(closes.length).fill(null);
  const lower: (number | null)[] = new Array(closes.length).fill(null);
  for (let i = period - 1; i < closes.length; i++) {
    const slice = closes.slice(i - period + 1, i + 1);
    const mean = slice.reduce((a, b) => a + b, 0) / period;
    const sd = Math.sqrt(slice.reduce((a, b) => a + (b - mean) ** 2, 0) / period);
    mid[i] = mean;
    upper[i] = mean + mult * sd;
    lower[i] = mean - mult * sd;
  }
  return { upper, mid, lower };
}

/** Local pivot highs/lows clustered into support/resistance zones. */
export function supportResistance(
  candles: Ohlc[],
  opts: { pivotK?: number; tolerance?: number; maxZones?: number } = {},
): SrZone[] {
  const { pivotK = 3, tolerance = 0.0015, maxZones = 4 } = opts;
  const n = candles.length;
  if (n < pivotK * 2 + 10) return [];

  const pivots: { price: number; kind: "support" | "resistance" }[] = [];
  for (let i = pivotK; i < n - pivotK; i++) {
    const c = candles[i];
    let isHigh = true;
    let isLow = true;
    for (let j = 1; j <= pivotK; j++) {
      if (candles[i - j].high >= c.high || candles[i + j].high >= c.high) isHigh = false;
      if (candles[i - j].low <= c.low || candles[i + j].low <= c.low) isLow = false;
    }
    if (isHigh) pivots.push({ price: c.high, kind: "resistance" });
    if (isLow) pivots.push({ price: c.low, kind: "support" });
  }
  if (pivots.length === 0) return [];

  // cluster pivots within tolerance of each other
  const sorted = [...pivots].sort((a, b) => a.price - b.price);
  const clusters: { prices: number[]; kinds: Set<string> }[] = [];
  for (const p of sorted) {
    const last = clusters[clusters.length - 1];
    if (last && Math.abs(p.price - last.prices[last.prices.length - 1]) / p.price < tolerance) {
      last.prices.push(p.price);
      last.kinds.add(p.kind);
    } else {
      clusters.push({ prices: [p.price], kinds: new Set([p.kind]) });
    }
  }

  const lastClose = candles[n - 1].close;
  return clusters
    .map((c) => {
      const price = c.prices.reduce((a, b) => a + b, 0) / c.prices.length;
      const kinds = [...c.kinds];
      const kind =
        kinds.length > 1 ? "both" : kinds[0] === "support" ? "support" : "resistance";
      const relDist = Math.abs(price - lastClose) / lastClose;
      return { top: Math.max(...c.prices), bottom: Math.min(...c.prices), price, kind, touches: c.prices.length, relDist } as SrZone & { relDist: number };
    })
    // keep zones reasonably close to price — far-away zones are noise
    .filter((z) => z.relDist < 0.06)
    .sort((a, b) => b.touches - a.touches || a.relDist - b.relDist)
    .slice(0, maxZones)
    .map((z) => ({
      top: z.top,
      bottom: z.bottom,
      price: z.price,
      kind: z.kind,
      touches: z.touches,
    }));
}

export interface IndicatorSnapshot {
  close: number;
  rsi: number | null;
  ema20: number | null;
  ema50: number | null;
  ema200: number | null;
  bbUpper: number | null;
  bbMid: number | null;
  bbLower: number | null;
  bbPosition: number | null; // 0..1 within bands
  aboveEma20: boolean | null;
  aboveEma50: boolean | null;
  emaStack: "bullish" | "bearish" | "mixed" | null;
}

/** Snapshot of all tactic indicators at candle index i (for the "Why" panel). */
export function snapshotAt(candles: Ohlc[], i: number): IndicatorSnapshot | null {
  if (i < 0 || i >= candles.length) return null;
  const closes = candles.map((c) => c.close);
  const slice = closes.slice(0, i + 1);
  const e20 = ema(slice, 20)[slice.length - 1];
  const e50 = ema(slice, 50)[slice.length - 1];
  const e200 = slice.length >= 200 ? ema(slice, 200)[slice.length - 1] : null;
  const r = rsi(slice, 14)[slice.length - 1];
  const bb = bollinger(slice, 20, 2);
  const bu = bb.upper[bb.upper.length - 1];
  const bm = bb.mid[bb.mid.length - 1];
  const bl = bb.lower[bb.lower.length - 1];
  const close = candles[i].close;
  const bbPos = bu != null && bl != null && bu !== bl ? (close - bl) / (bu - bl) : null;
  let stack: IndicatorSnapshot["emaStack"] = null;
  if (e20 != null && e50 != null) {
    stack = e20 > e50 ? "bullish" : "bearish";
    if (e200 != null) {
      if (e20 > e50 && e50 > e200) stack = "bullish";
      else if (e20 < e50 && e50 < e200) stack = "bearish";
      else stack = "mixed";
    }
  }
  return {
    close,
    rsi: r,
    ema20: e20,
    ema50: e50,
    ema200: e200,
    bbUpper: bu,
    bbMid: bm,
    bbLower: bl,
    bbPosition: bbPos,
    aboveEma20: e20 != null ? close > e20 : null,
    aboveEma50: e50 != null ? close > e50 : null,
    emaStack: stack,
  };
}
