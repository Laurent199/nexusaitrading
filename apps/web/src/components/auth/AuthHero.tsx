const CHECKS = [
  { icon: "🤖", text: "AI-Driven Execution" },
  { icon: "🌐", text: "MT4 & MT5 Support" },
  { icon: "🛡️", text: "Automated Risk Guards" },
];

function Robot() {
  return (
    <div className="relative mx-auto w-40 sm:w-48">
      {/* hover shadow */}
      <div className="auth-shadow-pulse absolute -bottom-2 left-1/2 h-4 w-32 -translate-x-1/2 rounded-[100%] bg-black/60 blur-md" />
      <div className="auth-float relative">
        <svg viewBox="0 0 200 230" className="w-full drop-shadow-[0_0_35px_rgba(124,92,255,0.35)]" role="img" aria-label="NEXUS AI trading robot">
          <defs>
            <linearGradient id="rb-hull" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#2a3350" />
              <stop offset="55%" stopColor="#161d33" />
              <stop offset="100%" stopColor="#0b1020" />
            </linearGradient>
            <linearGradient id="rb-visor" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor="#22d3ee" />
              <stop offset="55%" stopColor="#818cf8" />
              <stop offset="100%" stopColor="#c084fc" />
            </linearGradient>
            <linearGradient id="rb-core" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#67e8f9" />
              <stop offset="100%" stopColor="#6366f1" />
            </linearGradient>
            <radialGradient id="rb-tip" cx="0.5" cy="0.4" r="0.6">
              <stop offset="0%" stopColor="#e879f9" />
              <stop offset="100%" stopColor="#7c3aed" />
            </radialGradient>
          </defs>

          {/* antenna */}
          <line x1="100" y1="18" x2="100" y2="34" stroke="#3b4767" strokeWidth="4" strokeLinecap="round" />
          <circle cx="100" cy="14" r="7" fill="url(#rb-tip)" className="auth-glow" />
          <circle cx="100" cy="14" r="12" fill="none" stroke="#c084fc" strokeOpacity="0.35" strokeWidth="1.5" className="pulse-ring" style={{ transformOrigin: "100px 14px" }} />

          {/* ears */}
          <rect x="44" y="72" width="12" height="26" rx="6" fill="#101830" stroke="#2c3a5e" strokeWidth="1.5" />
          <rect x="144" y="72" width="12" height="26" rx="6" fill="#101830" stroke="#2c3a5e" strokeWidth="1.5" />
          <circle cx="50" cy="85" r="3" fill="#22d3ee" opacity="0.8" />
          <circle cx="150" cy="85" r="3" fill="#22d3ee" opacity="0.8" />

          {/* head */}
          <rect x="55" y="34" width="90" height="72" rx="20" fill="url(#rb-hull)" stroke="#35436b" strokeWidth="1.5" />
          {/* visor */}
          <rect x="68" y="52" width="64" height="30" rx="15" fill="url(#rb-visor)" opacity="0.95" />
          {/* eyes */}
          <g className="auth-blink">
            <rect x="80" y="62" width="18" height="10" rx="5" fill="#0b1020" opacity="0.9" />
            <rect x="102" y="62" width="18" height="10" rx="5" fill="#0b1020" opacity="0.9" />
            <rect x="83" y="64.5" width="12" height="5" rx="2.5" fill="#e0faff" />
            <rect x="105" y="64.5" width="12" height="5" rx="2.5" fill="#e0faff" />
          </g>
          {/* mouth grill */}
          <g stroke="#3b4767" strokeWidth="2" strokeLinecap="round">
            <line x1="86" y1="94" x2="114" y2="94" />
            <line x1="90" y1="99" x2="110" y2="99" />
          </g>

          {/* neck */}
          <rect x="90" y="104" width="20" height="12" rx="4" fill="#0d1428" stroke="#2c3a5e" strokeWidth="1" />

          {/* torso */}
          <rect x="58" y="114" width="84" height="76" rx="18" fill="url(#rb-hull)" stroke="#35436b" strokeWidth="1.5" />
          {/* chest core */}
          <circle cx="100" cy="146" r="17" fill="none" stroke="url(#rb-core)" strokeWidth="2.5" opacity="0.9" className="auth-glow" />
          <circle cx="100" cy="146" r="9" fill="url(#rb-core)" className="auth-glow" />
          {/* chest lights */}
          <circle cx="72" cy="132" r="2.5" fill="#22d3ee" opacity="0.7" />
          <circle cx="128" cy="132" r="2.5" fill="#c084fc" opacity="0.7" />
          <circle cx="72" cy="164" r="2.5" fill="#c084fc" opacity="0.6" />
          <circle cx="128" cy="164" r="2.5" fill="#22d3ee" opacity="0.6" />

          {/* arms */}
          <rect x="38" y="124" width="16" height="44" rx="8" fill="#131b31" stroke="#2c3a5e" strokeWidth="1.2" transform="rotate(10 46 132)" />
          <rect x="146" y="124" width="16" height="44" rx="8" fill="#131b31" stroke="#2c3a5e" strokeWidth="1.2" transform="rotate(-10 154 132)" />
          <circle cx="42" cy="170" r="7" fill="#0d1428" stroke="#35436b" strokeWidth="1.2" />
          <circle cx="158" cy="170" r="7" fill="#0d1428" stroke="#35436b" strokeWidth="1.2" />
        </svg>
      </div>
    </div>
  );
}

export default function AuthHero() {
  return (
    <div className="flex flex-col items-center text-center">
      <div className="auth-slide-left">
        <Robot />
      </div>

      <div className="auth-slide-left auth-delay-1 mt-2">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/logo.webp" alt="NEXUS" className="mx-auto mb-3 h-10 w-auto rounded-lg" />
        <h2 className="text-3xl font-bold leading-[1.1] text-white sm:text-4xl">
          Automate Your Edge.
          <br />
          <span className="bg-gradient-to-r from-cyan-300 via-indigo-300 to-fuchsia-300 bg-clip-text text-transparent">
            Trade Smarter.
          </span>
        </h2>
        <p className="mx-auto mt-3 max-w-md text-sm leading-6 text-white/60 sm:text-base">
          The ultimate multi-broker AI trading ecosystem. Built for speed,
          secured by institutional-grade risk management.
        </p>
      </div>

      <ul className="auth-slide-left auth-delay-2 mt-5 flex flex-wrap items-center justify-center gap-2.5">
        {CHECKS.map((c) => (
          <li
            key={c.text}
            className="flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.05] px-3.5 py-1.5 text-xs font-medium text-white/80 backdrop-blur-sm sm:text-sm"
          >
            <span className="flex h-5 w-5 items-center justify-center rounded-full bg-emerald-400/15 text-[11px]">
              {c.icon}
            </span>
            {c.text}
          </li>
        ))}
      </ul>
    </div>
  );
}
