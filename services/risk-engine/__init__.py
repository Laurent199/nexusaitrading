"""Risk engine: exposure limits, validators, kill switch.

Sprint 5 scope. The API enforces the global kill switch and per-account
flags today (apps/api/app/services/risk_service.py); deep exposure checks
against live broker state live here.
"""
