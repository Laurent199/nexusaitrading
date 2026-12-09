"""Execution gateway: order manager, broker adapters, reconciliation.

Sprint 5 scope. Receives validated order requests from the API and
dispatches them to the MT5/MT4 Expert Advisors. Never accepts orders
directly from the AI engine.
"""
