from app.api.v1.trading import realized_pnl_shares


def test_realized_pnl_shares_use_dollar_amounts_not_trade_counts():
    win_share, loss_share = realized_pnl_shares(625.28, 19.97)

    assert win_share == 96.9
    assert loss_share == 3.1


def test_realized_pnl_shares_handles_only_wins():
    assert realized_pnl_shares(100.0, 0.0) == (100.0, 0.0)


def test_realized_pnl_shares_is_empty_without_closed_pnl():
    assert realized_pnl_shares(0.0, 0.0) == (None, None)