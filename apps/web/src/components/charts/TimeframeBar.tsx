"use client";

export const ALL_TIMEFRAMES = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"] as const;

export default function TimeframeBar({
  value,
  onChange,
  options = ALL_TIMEFRAMES,
}: {
  value: string;
  onChange: (tf: string) => void;
  options?: readonly string[];
}) {
  return (
    <div className="flex rounded border border-nexus-border">
      {options.map((tf) => (
        <button
          key={tf}
          type="button"
          onClick={() => onChange(tf)}
          className={`min-h-9 px-2.5 font-mono text-[11px] transition ${
            value === tf
              ? "bg-gradient-to-r from-indigo-500/30 to-fuchsia-500/30 text-white"
              : "text-nexus-muted hover:text-nexus-text"
          }`}
        >
          {tf}
        </button>
      ))}
    </div>
  );
}
