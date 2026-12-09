"""NEXUS MT5 Python bridge.

Runs on the Windows host where the MT5 terminal is installed. Exposes a
local HTTP/WebSocket endpoint that the market-data and execution services
call. Requires the `MetaTrader5` package and a logged-in terminal.

Endpoints (Sprint 2/5):
  GET  /health
  GET  /quote/{symbol}
  GET  /candles/{symbol}/{timeframe}
  POST /order          (execution gateway only, token-authenticated)
"""
