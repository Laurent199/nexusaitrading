"use client";

import { useState } from "react";

export function AuthInput({
  label,
  type = "text",
  value,
  onChange,
  placeholder,
  required,
  minLength,
  autoComplete,
  icon,
  invalid,
}: {
  label: string;
  type?: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  required?: boolean;
  minLength?: number;
  autoComplete?: string;
  icon?: React.ReactNode;
  invalid?: boolean;
}) {
  const [show, setShow] = useState(false);
  const isPassword = type === "password";
  const inputType = isPassword && show ? "text" : type;

  return (
    <label className="block">
      <span className="mb-1.5 block text-[10px] font-semibold uppercase tracking-[0.18em] text-nexus-muted">
        {label}
      </span>
      <span className="relative block">
        {icon && (
          <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-nexus-muted">
            {icon}
          </span>
        )}
        <input
          type={inputType}
          required={required}
          minLength={minLength}
          autoComplete={autoComplete}
          placeholder={placeholder}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className={`w-full rounded-lg border bg-nexus-bg/80 py-3 text-sm text-nexus-text outline-none transition placeholder:text-nexus-muted/50 focus:ring-2 ${
            icon ? "pl-10 pr-4" : "px-4"
          } ${isPassword ? "pr-12" : ""} ${
            invalid
              ? "border-bear/70 focus:border-bear focus:ring-bear/20"
              : "border-nexus-border focus:border-bull/60 focus:ring-bull/15"
          }`}
        />
        {isPassword && (
          <button
            type="button"
            onClick={() => setShow((s) => !s)}
            aria-label={show ? "Hide password" : "Show password"}
            className="absolute right-3 top-1/2 -translate-y-1/2 text-[10px] font-medium uppercase tracking-wider text-nexus-muted transition hover:text-nexus-text"
          >
            {show ? "Hide" : "Show"}
          </button>
        )}
      </span>
    </label>
  );
}

export function AuthSubmit({
  loading,
  loadingLabel,
  label,
}: {
  loading: boolean;
  loadingLabel: string;
  label: string;
}) {
  return (
    <button
      type="submit"
      disabled={loading}
      className="btn-primary group flex min-h-12 w-full items-center justify-center gap-2 overflow-hidden rounded-lg px-4 text-sm"
    >
      {loading && (
        <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" />
      )}
      {loading ? loadingLabel : label}
    </button>
  );
}
