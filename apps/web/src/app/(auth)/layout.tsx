import AuthHero from "@/components/auth/AuthHero";
import PwaInstallButton from "@/components/layout/PwaInstallButton";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative min-h-dvh overflow-hidden bg-[#070b1f]">
      {/* breathing page background */}
      <div className="auth-breathe pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_15%_0%,rgba(99,102,241,0.16),transparent_55%),radial-gradient(ellipse_at_90%_100%,rgba(168,85,247,0.14),transparent_55%),radial-gradient(ellipse_at_55%_55%,rgba(34,211,238,0.06),transparent_60%)]" />
      {/* faint data grid */}
      <div
        className="pointer-events-none absolute inset-0 opacity-[0.07]"
        style={{
          backgroundImage:
            "linear-gradient(rgba(148,163,184,0.5) 1px, transparent 1px), linear-gradient(90deg, rgba(148,163,184,0.5) 1px, transparent 1px)",
          backgroundSize: "48px 48px",
        }}
      />

      <div className="safe-auth-layout relative z-10 mx-auto flex min-h-dvh w-full max-w-3xl flex-col items-center justify-center gap-7 px-4 py-10 sm:gap-9">
        <AuthHero />

        <div className="auth-slide-right w-full max-w-md">
          <div className="rounded-2xl border border-white/10 bg-white/[0.05] p-6 shadow-2xl shadow-black/50 backdrop-blur-xl sm:p-8">
            {children}
          </div>
          <p className="auth-slide-right auth-delay-1 mt-4 text-center text-[10px] uppercase tracking-[0.2em] text-white/40">
            NEXUS Auto Trading · Market Intelligence Terminal
          </p>
        </div>
      </div>

      <div className="absolute right-4 top-4 z-20">
        <PwaInstallButton />
      </div>
    </div>
  );
}
