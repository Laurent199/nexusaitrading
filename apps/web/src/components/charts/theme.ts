import { ColorType, CrosshairMode, LineStyle, type ChartOptions, type DeepPartial } from "lightweight-charts";

export const BULL = "#34d399";
export const BEAR = "#f87171";
export const WARN = "#fbbf24";
export const AI_LINE = "#818cf8";
export const GRID = "rgba(148, 163, 184, 0.07)";
export const TEXT = "#9aa8cc";

export function baseChartOptions(): DeepPartial<ChartOptions> {
  return {
    autoSize: true,
    layout: {
      background: { type: ColorType.Solid, color: "transparent" },
      textColor: TEXT,
      fontFamily: "var(--font-geist-mono), monospace",
      fontSize: 10,
      attributionLogo: false,
    },
    grid: {
      vertLines: { color: GRID },
      horzLines: { color: GRID },
    },
    rightPriceScale: {
      borderColor: "rgba(148,163,184,0.15)",
      scaleMargins: { top: 0.08, bottom: 0.22 },
    },
    timeScale: {
      borderColor: "rgba(148,163,184,0.15)",
      timeVisible: true,
      secondsVisible: false,
      rightOffset: 6,
    },
    crosshair: {
      mode: CrosshairMode.Magnet,
      vertLine: { color: "rgba(129,140,248,0.4)", labelBackgroundColor: "#312e81" },
      horzLine: { color: "rgba(129,140,248,0.4)", labelBackgroundColor: "#312e81" },
    },
    localization: { locale: "en-US" },
  };
}

export const candleSeriesOptions = {
  upColor: BULL,
  downColor: BEAR,
  wickUpColor: BULL,
  wickDownColor: BEAR,
  borderVisible: false,
};

export function lineOptions(color: string, width = 1, style: LineStyle = LineStyle.Solid) {
  return {
    color,
    lineWidth: width as 1 | 2 | 3 | 4,
    lineStyle: style,
    priceLineVisible: false,
    lastValueVisible: false,
    crosshairMarkerVisible: false,
  };
}

export function histogramOptions(color: string, scaleId = "") {
  return {
    color,
    priceFormat: { type: "volume" as const },
    priceScaleId: scaleId,
    lastValueVisible: false,
    priceLineVisible: false,
  };
}

export function areaOptions(color: string) {
  return {
    lineColor: color,
    topColor: `${color}44`,
    bottomColor: `${color}05`,
    lineWidth: 2 as const,
    priceLineVisible: false,
    crosshairMarkerVisible: true,
  };
}
