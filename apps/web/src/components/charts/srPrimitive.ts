import type { CanvasRenderingTarget2D } from "fancy-canvas";
import {
  type IPrimitivePaneRenderer,
  type IPrimitivePaneView,
  type ISeriesApi,
  type ISeriesPrimitive,
  type SeriesAttachedParameter,
  type Time,
} from "lightweight-charts";
import type { SrZone } from "./indicators";

class ZoneRenderer implements IPrimitivePaneRenderer {
  constructor(
    private zones: SrZone[],
    private series: ISeriesApi<"Candlestick">,
  ) {}

  draw(target: CanvasRenderingTarget2D): void {
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      for (const z of this.zones) {
        const yTop = this.series.priceToCoordinate(z.top);
        const yBottom = this.series.priceToCoordinate(z.bottom);
        if (yTop === null || yBottom === null) continue;
        const top = Math.min(yTop, yBottom);
        const bottom = Math.max(yTop, yBottom);
        const isSupport = z.kind === "support" || z.kind === "both";
        const isRes = z.kind === "resistance" || z.kind === "both";
        const color =
          isSupport && isRes
            ? "rgba(251,191,36,0.07)"
            : isSupport
              ? "rgba(52,211,153,0.08)"
              : "rgba(248,113,113,0.08)";
        const edge =
          isSupport && isRes
            ? "rgba(251,191,36,0.35)"
            : isSupport
              ? "rgba(52,211,153,0.4)"
              : "rgba(248,113,113,0.4)";
        ctx.fillStyle = color;
        ctx.fillRect(0, top, mediaSize.width, bottom - top);
        ctx.strokeStyle = edge;
        ctx.lineWidth = 1;
        ctx.setLineDash([6, 4]);
        ctx.beginPath();
        ctx.moveTo(0, top);
        ctx.lineTo(mediaSize.width, top);
        ctx.moveTo(0, bottom);
        ctx.lineTo(mediaSize.width, bottom);
        ctx.stroke();
        ctx.setLineDash([]);
      }
    });
  }
}

class ZonePaneView implements IPrimitivePaneView {
  constructor(private primitive: SRZonesPrimitive) {}
  zOrder() {
    return "bottom" as const;
  }
  renderer() {
    return new ZoneRenderer(this.primitive.zones, this.primitive.series!);
  }
}

export class SRZonesPrimitive implements ISeriesPrimitive<Time> {
  zones: SrZone[] = [];
  series: ISeriesApi<"Candlestick"> | null = null;

  attached(param: SeriesAttachedParameter<Time, "Candlestick">) {
    this.series = param.series as ISeriesApi<"Candlestick">;
  }
  detached() {
    this.series = null;
  }
  updateAllViews() {}
  paneViews() {
    return [new ZonePaneView(this)];
  }
}
