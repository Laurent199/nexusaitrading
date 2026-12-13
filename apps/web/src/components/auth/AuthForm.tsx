"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, setToken } from "@/lib/api";
import { AuthInput, AuthSubmit } from "./AuthInput";

type Mode = "login" | "signup";

function GoogleIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden="true">
      <path fill="#4285F4" d="M23.5 12.3c0-.9-.1-1.5-.3-2.2H12v4.3h6.5c-.1 1.1-.8 2.7-2.4 3.8l-.02.15 3.5 2.7.24.02c2.2-2 3.5-5 3.5-8.8z" />
      <path fill="#34A853" d="M12 24c3.2 0 5.9-1.1 7.9-2.9l-3.8-2.9c-1 .7-2.4 1.2-4.1 1.2-3.1 0-5.8-2.1-6.8-5l-.14.01-3.6 2.8-.05.13C3.4 21.3 7.4 24 12 24z" />
      <path fill="#FBBC05" d="M5.2 14.4c-.25-.75-.4-1.55-.4-2.4s.15-1.65.4-2.4l-.01-.16-3.65-2.8-.12.06C.5 8.3 0 10.1 0 12s.5 3.7 1.4 5.3l3.8-2.9z" />
      <path fill="#EA4335" d="M12 4.6c2.2 0 3.7.95 4.55 1.75l3.3-3.2C18 1.2 15.2 0 12 0 7.4 0 3.4 2.7 1.4 6.7l3.8 2.9c1-2.9 3.7-5 6.8-5z" />
    </svg>
  );
}

function AppleIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4 fill-current" aria-hidden="true">
      <path d="M17.05 12.54c-.03-2.9 2.37-4.29 2.48-4.36-1.35-1.98-3.46-2.25-4.21-2.28-1.79-.18-3.5 1.06-4.4 1.06-.91 0-2.31-1.03-3.8-1-1.95.03-3.76 1.14-4.76 2.88-2.03 3.52-.52 8.74 1.46 11.6.97 1.4 2.12 2.97 3.63 2.91 1.46-.06 2.01-.94 3.77-.94s2.26.94 3.8.91c1.57-.02 2.57-1.42 3.53-2.83 1.11-1.63 1.57-3.21 1.6-3.29-.04-.02-3.07-1.18-3.1-4.66zM14.16 4.06c.8-.97 1.34-2.32 1.19-3.66-1.15.05-2.55.77-3.38 1.74-.74.86-1.39 2.23-1.22 3.55 1.29.1 2.6-.65 3.41-1.63z" />
    </svg>
  );
}

function MailIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden="true">
      <rect x="3" y="5" width="18" height="14" rx="2" />
      <path d="m3 7 9 6 9-6" />
    </svg>
  );
}

function LockIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden="true">
      <rect x="5" y="11" width="14" height="9" rx="2" />
      <path d="M8 11V7a4 4 0 0 1 8 0v4" />
    </svg>
  );
}

function UserIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden="true">
      <circle cx="12" cy="8" r="4" />
      <path d="M4 21c0-4 3.5-6.5 8-6.5s8 2.5 8 6.5" />
    </svg>
  );
}

const DISPOSABLE_DOMAINS = new Set([
  "mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com",
  "temp-mail.org", "yopmail.com", "throwawaymail.com", "maildrop.cc",
  "dispostable.com", "trashmail.com", "fakeinbox.com", "mintemail.com",
  "tempinbox.com", "mohmal.com", "emailondeck.com", "tempmailo.com",
  "tmpmail.org", "tmpmail.net", "emailfake.com", "moakt.com",
]);

function passwordScore(pw: string): number {
  let s = 0;
  if (pw.length >= 8) s++;
  if (/[a-z]/.test(pw)) s++;
  if (/[A-Z]/.test(pw)) s++;
  if (/\d/.test(pw)) s++;
  if (/[^A-Za-z0-9]/.test(pw)) s++;
  return s;
}

const STRENGTH_LABEL = ["", "Weak", "Fair", "Good", "Strong", "Very strong"];
const STRENGTH_COLOR = ["", "bg-bear", "bg-amber-400", "bg-yellow-300", "bg-bull", "bg-bull"];

export default function AuthForm({ initialMode }: { initialMode: Mode }) {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>(initialMode);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPw, setConfirmPw] = useState("");
  const [rememberMe, setRememberMe] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [shake, setShake] = useState(false);
  const [loading, setLoading] = useState(false);
  const [socialNote, setSocialNote] = useState<string | null>(null);
  const [refCode, setRefCode] = useState("");

  // Prefill referral code from ?ref=CODE (e.g. partner link → register)
  useEffect(() => {
    const ref = new URLSearchParams(window.location.search).get("ref");
    if (!ref) return;
    const code = ref.trim().toLowerCase().slice(0, 40);
    const id = setTimeout(() => setRefCode(code), 0);
    return () => clearTimeout(id);
  }, []);

  const isLogin = mode === "login";

  const fail = (message: string, field?: "email" | "password" | "name") => {
    setError(message);
    setFieldError(field ?? null);
    setShake(true);
    setTimeout(() => setShake(false), 500);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFieldError(null);
    setSocialNote(null);

    if (mode === "signup") {
      const domain = email.split("@")[1]?.toLowerCase() ?? "";
      if (!email.includes("@") || !email.includes(".") || DISPOSABLE_DOMAINS.has(domain)) {
        fail("Please enter a valid, real email address", "email");
        return;
      }
      if (passwordScore(password) < 4) {
        fail("Password needs 8+ chars with upper, lower, number and symbol", "password");
        return;
      }
      if (password !== confirmPw) {
        fail("Passwords do not match", "password");
        return;
      }
    }

    setLoading(true);
    try {
      if (!isLogin) {
        await api("/auth/register", {
          method: "POST",
          body: JSON.stringify({
            email,
            password,
            full_name: name || null,
            referral_code: refCode.trim() || null,
          }),
        });
      }
      const res = await api<{ access_token: string }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setToken(res.access_token, rememberMe);
      router.push("/dashboard");
    } catch (err) {
      fail(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  const switchMode = (next: Mode) => {
    setMode(next);
    setError(null);
    setFieldError(null);
    setSocialNote(null);
  };

  return (
    <div className={shake ? "auth-shake" : ""}>
      {/* mode toggle */}
      <div className="mb-7 grid grid-cols-2 rounded-xl border border-nexus-border bg-nexus-bg/60 p-1">
        {(["login", "signup"] as const).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => switchMode(m)}
            className={`min-h-11 rounded-lg text-sm font-medium transition ${
              mode === m
                ? "bg-gradient-to-r from-[#16a36a] to-[#0e7a4d] text-white shadow-lg shadow-emerald-500/25"
                : "text-nexus-muted hover:text-nexus-text"
            }`}
          >
            {m === "login" ? "Sign In" : "Sign Up"}
          </button>
        ))}
      </div>

      <form onSubmit={submit} className="space-y-4">
        {!isLogin && (
          <AuthInput
            label="Full name"
            type="text"
            autoComplete="name"
            placeholder="Jane Trader"
            value={name}
            onChange={setName}
            icon={<UserIcon />}
            invalid={fieldError === "name"}
          />
        )}
        {!isLogin && (
          <AuthInput
            label="Referral code"
            type="text"
            autoComplete="off"
            placeholder="Optional — e.g. brokerx"
            value={refCode}
            onChange={setRefCode}
            icon={
              <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden="true">
                <path d="M20 12v8H4v-8" />
                <path d="m22 7-10-5L2 7l10 5 10-5z" />
                <path d="M12 22V12" />
              </svg>
            }
          />
        )}
        <AuthInput
          label="Email"
          type="email"
          required
          autoComplete="email"
          placeholder="you@example.com"
          value={email}
          onChange={setEmail}
          icon={<MailIcon />}
          invalid={fieldError === "email"}
        />
        <AuthInput
          label="Password"
          type="password"
          required
          minLength={isLogin ? undefined : 8}
          autoComplete={isLogin ? "current-password" : "new-password"}
          placeholder={isLogin ? "••••••••" : "Minimum 8 characters"}
          value={password}
          onChange={setPassword}
          icon={<LockIcon />}
          invalid={fieldError === "password"}
        />
        {!isLogin && password.length > 0 && (
          <div className="-mt-2">
            <div className="flex gap-1">
              {[1, 2, 3, 4, 5].map((i) => (
                <span
                  key={i}
                  className={`h-1 flex-1 rounded-full ${i <= passwordScore(password) ? STRENGTH_COLOR[passwordScore(password)] : "bg-nexus-border"}`}
                />
              ))}
            </div>
            <p className="mt-1 text-[10px] text-nexus-muted">
              {STRENGTH_LABEL[passwordScore(password)]} — use 8+ chars with upper, lower, number &amp; symbol
            </p>
          </div>
        )}
        {!isLogin && (
          <AuthInput
            label="Confirm password"
            type="password"
            required
            autoComplete="new-password"
            placeholder="Repeat your password"
            value={confirmPw}
            onChange={setConfirmPw}
            icon={<LockIcon />}
            invalid={fieldError === "password" && confirmPw.length > 0 && confirmPw !== password}
          />
        )}
        {isLogin && (
          <label className="flex cursor-pointer items-center gap-2 text-xs text-nexus-muted">
            <input
              type="checkbox"
              checked={rememberMe}
              onChange={(e) => setRememberMe(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-nexus-border accent-emerald-500"
            />
            Remember me on this device
          </label>
        )}

        {error && (
          <p className="rounded-lg border border-bear/40 bg-bear/10 px-3 py-2 text-xs text-bear">
            {error}
          </p>
        )}
        {socialNote && (
          <p className="rounded-lg border border-nexus-border bg-nexus-bg/60 px-3 py-2 text-xs text-nexus-muted">
            {socialNote}
          </p>
        )}

        <AuthSubmit
          loading={loading}
          loadingLabel={isLogin ? "Signing in…" : "Creating account…"}
          label={isLogin ? "Sign In" : "Create Account"}
        />

        <div className="flex items-center gap-3">
          <span className="h-px flex-1 bg-nexus-border" />
          <span className="text-[10px] uppercase tracking-widest text-nexus-muted">or continue with</span>
          <span className="h-px flex-1 bg-nexus-border" />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <button
            type="button"
            onClick={() => setSocialNote("Google sign-in is coming soon — use email for now.")}
            className="flex min-h-11 items-center justify-center gap-2 rounded-lg border border-nexus-border bg-nexus-bg/60 px-3 text-xs font-medium text-nexus-text transition hover:border-nexus-muted hover:bg-nexus-bg"
          >
            <GoogleIcon /> Google
          </button>
          <button
            type="button"
            onClick={() => setSocialNote("Apple sign-in is coming soon — use email for now.")}
            className="flex min-h-11 items-center justify-center gap-2 rounded-lg border border-nexus-border bg-nexus-bg/60 px-3 text-xs font-medium text-nexus-text transition hover:border-nexus-muted hover:bg-nexus-bg"
          >
            <AppleIcon /> Apple
          </button>
        </div>
      </form>

      <p className="mt-5 text-center text-[11px] leading-5 text-nexus-muted">
        {isLogin
          ? "Protected by institutional-grade encryption."
          : "By creating an account you agree to our terms. Trading involves substantial risk of loss."}
      </p>
    </div>
  );
}
