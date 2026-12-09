"""Risk engine service (API-side checks).

The standalone risk-engine service performs deep exposure checks. This
module enforces the non-negotiable API-level rules: global kill switch,
per-account automation flag, and confirmation mode.
"""

from app.config import get_settings
from app.models.trading import ExecutionSetting

settings = get_settings()


class RiskRejection(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def check_order_request(settings_row: ExecutionSetting | None, require_confirmation: bool = False) -> None:
    """Raise RiskRejection if the order must not proceed."""
    if not settings.trading_enabled:
        raise RiskRejection("Automated trading is disabled platform-wide")
    if settings_row is None or not settings_row.enabled:
        raise RiskRejection("Automated trading is not enabled for this account")
    if settings.execution_mode == "confirmation" or (settings_row.require_confirmation and require_confirmation):
        raise RiskRejection("Execution mode requires manual confirmation")
    if settings.execution_mode == "manual":
        raise RiskRejection("Manual mode: orders must be placed by the user in their terminal")
