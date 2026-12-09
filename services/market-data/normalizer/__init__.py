"""Symbol and timeframe normalization shared by all providers."""

# NEXUS canonical symbol -> candidate broker/provider symbols
SYMBOL_ALIASES = {
    "EUR/USD": ["EURUSD", "EURUSDm", "EURUSD.a", "EURUSD_"],
    "GBP/USD": ["GBPUSD", "GBPUSDm", "GBPUSD.a", "GBPUSD_"],
    "USD/JPY": ["USDJPY", "USDJPYm", "USDJPY.a"],
    "XAU/USD": ["XAUUSD", "GOLD", "GOLDm", "XAUUSD.a"],
}

TF_MINUTES = {
    "M1": 1,
    "M5": 5,
    "M15": 15,
    "M30": 30,
    "H1": 60,
    "H4": 240,
    "D1": 1440,
}


def canonical_symbol(symbol: str) -> str:
    """Normalize any provider symbol to NEXUS canonical form (EUR/USD)."""
    s = symbol.upper().replace("_", "/").replace(".", "")
    for base in ("EUR", "GBP", "USD", "JPY", "AUD", "NZD", "CAD", "CHF", "XAU", "XAG"):
        for quote in ("USD", "JPY", "EUR", "GBP", "AUD", "NZD", "CAD", "CHF"):
            if s == base + quote:
                return f"{base}/{quote}"
    # Metals without slash convention
    if s in ("GOLD", "XAUUSD"):
        return "XAU/USD"
    if s in ("SILVER", "XAGUSD"):
        return "XAG/USD"
    return symbol.upper()


def resolve_symbol(symbol: str) -> list[str]:
    """Candidate provider symbols to try, most likely first."""
    canon = canonical_symbol(symbol)
    aliases = SYMBOL_ALIASES.get(canon, [])
    compact = canon.replace("/", "")
    return [compact, *aliases]


def timeframe_to_timedelta(timeframe: str):
    from datetime import timedelta

    minutes = TF_MINUTES.get(timeframe.upper())
    if minutes is None:
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    return timedelta(minutes=minutes)
