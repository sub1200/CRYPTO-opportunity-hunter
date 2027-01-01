"""Backtest correctness tests (no look-ahead, costs, metrics, walk-forward)."""
from conftest import make_candles
from hunter.backtest import BacktestConfig, compute_metrics, run_backtest, walk_forward
from hunter.signals import build_trade_plan
from hunter.config import Settings
from hunter.indicators import compute_indicators


def test_compute_metrics_on_known_trades():
    trades = [
        {"pnl": 10.0, "return_pct": 1.0, "bars_held": 2},
        {"pnl": -5.0, "return_pct": -0.5, "bars_held": 3},
        {"pnl": 20.0, "return_pct": 2.0, "bars_held": 1},
    ]
    equity = [1000.0, 1010.0, 1005.0, 1025.0]
    m = compute_metrics(trades, equity, 1000.0)
    assert m["sample_size"] == 3
    assert m["sample_adequate"] is False
    assert abs(m["win_rate"] - 2 / 3) < 1e-4
    assert m["profit_factor"] == 6.0
    assert abs(m["expectancy"] - 25.0 / 3) < 1e-3
    assert m["average_win"] == 15.0
    assert m["average_loss"] == -5.0
    # peak 1010 -> trough 1005 = 0.495%
    assert abs(m["max_drawdown_pct"] - (5.0 / 1010.0 * 100.0)) < 0.01
    assert m["total_return_pct"] == 2.5


def test_backtest_empty_data():
    res = run_backtest(None, BacktestConfig())
    assert res["metrics"]["sample_size"] == 0
    assert res["equity_curve"] == [1000.0]


def test_backtest_no_lookahead_entries_strictly_after_signal():
    df = compute_indicators(make_candles(360, trend=0.0008, noise=0.005, seed=3))
    cfg = BacktestConfig(min_score=0.0, min_agreement=0.0, window=100, max_holding_bars=8,
                         entry_expiry_bars=3, notional=1000.0)
    res = run_backtest(df, cfg, Settings(db_path=":memory:"))
    assert res["metrics"]["sample_size"] > 0
    for t in res["trades"]:
        assert t["entry_bar"] > t["signal_bar"], "entry must occur strictly after the signal bar"
        assert t["entry_ts"] > t["signal_ts"]
        assert t["bars_held"] >= 1


def test_fees_reduce_returns():
    df = compute_indicators(make_candles(360, trend=0.0008, noise=0.005, seed=3))
    base = BacktestConfig(min_score=0.0, min_agreement=0.0, window=100, max_holding_bars=8)
    no_fee = run_backtest(df, BacktestConfig(**{**base.__dict__, "fee_bps": 0.0}), Settings(db_path=":memory:"))
    high_fee = run_backtest(df, BacktestConfig(**{**base.__dict__, "fee_bps": 100.0}), Settings(db_path=":memory:"))
    assert no_fee["metrics"]["sample_size"] == high_fee["metrics"]["sample_size"]
    assert no_fee["equity_curve"][-1] > high_fee["equity_curve"][-1]


def test_swap_funding_is_charged():
    df = compute_indicators(make_candles(360, trend=0.0008, noise=0.005, seed=3))
    base = BacktestConfig(min_score=0.0, min_agreement=0.0, window=100, max_holding_bars=8)
    spot = run_backtest(df, BacktestConfig(**{**base.__dict__, "is_swap": False}), Settings(db_path=":memory:"))
    swap = run_backtest(df, BacktestConfig(**{**base.__dict__, "is_swap": True,
                                               "funding_bps_per_8h": 10.0}), Settings(db_path=":memory:"))
    assert spot["equity_curve"][-1] > swap["equity_curve"][-1]


def test_walk_forward_returns_folds_and_oos():
    df = compute_indicators(make_candles(700, trend=0.0006, noise=0.006, seed=11))
    cfg = BacktestConfig(min_score=60.0, window=100, max_holding_bars=8)
    wf = walk_forward(df, cfg, folds=2, param_grid=[0.0, 65.0], settings=Settings(db_path=":memory:"))
    assert len(wf["folds"]) == 2
    for fold in wf["folds"]:
        assert fold["chosen_min_score"] in (0.0, 65.0)
        assert "out_of_sample" in fold
    assert "out_of_sample" in wf
    assert wf["total_oos_trades"] == wf["out_of_sample"]["sample_size"]


def test_stop_is_counted_when_hit_on_entry_candle(monkeypatch):
    import hunter.backtest as backtest

    df = make_candles(125, trend=0.0, noise=0.001, seed=19)
    plan = build_trade_plan("LONG", 100.0, 2.0, {}, Settings(db_path=":memory:"))
    entry_bar = 101
    # make_candles uses a DatetimeIndex; mutate by row position, not label.
    for column, value in {
        "open": plan.entry_high,
        "high": plan.entry_high + 0.1,
        "low": plan.stop_loss - 0.1,
        "close": plan.stop_loss,
    }.items():
        df.iloc[entry_bar, df.columns.get_loc(column)] = value

    def fake_setup(data, i, cfg, settings):
        if i == 100:
            return {"direction": "LONG", "plan": plan, "score": 80.0,
                    "state": "CONFIRMED", "signal_bar": i}
        return None

    monkeypatch.setattr(backtest, "_setup_at", fake_setup)
    cfg = BacktestConfig(window=100, fee_bps=0.0, slippage_bps=0.0,
                         max_holding_bars=8, entry_expiry_bars=3)
    result = run_backtest(df, cfg, Settings(db_path=":memory:"))

    assert result["trades"]
    trade = result["trades"][0]
    assert trade["entry_bar"] == entry_bar
    assert trade["exit_ts"] == int(df.iloc[entry_bar]["ts"])
    assert trade["bars_held"] == 0
    assert trade["pnl"] < 0



def test_open_position_is_marked_to_market_at_end_of_data(monkeypatch):
    import hunter.backtest as backtest

    df = make_candles(125, trend=0.0, noise=0.001, seed=23)
    plan = build_trade_plan("LONG", 100.0, 2.0, {}, Settings(db_path=":memory:"))
    final_bar = len(df) - 1
    final_values = {
        "open": plan.entry_high,
        "high": plan.tp1 - 0.1,
        "low": plan.entry_low,
        "close": plan.entry_high,
    }
    for column, value in final_values.items():
        df.iloc[final_bar, df.columns.get_loc(column)] = value

    def fake_setup(data, i, cfg, settings):
        if i == final_bar - 1:
            return {"direction": "LONG", "plan": plan, "score": 80.0,
                    "state": "CONFIRMED", "signal_bar": i}
        return None

    monkeypatch.setattr(backtest, "_setup_at", fake_setup)
    cfg = BacktestConfig(window=100, fee_bps=0.0, slippage_bps=0.0,
                         max_holding_bars=100, entry_expiry_bars=3)
    result = run_backtest(df, cfg, Settings(db_path=":memory:"))

    assert len(result["trades"]) == 1
    trade = result["trades"][0]
    assert trade["exit_reason"] == "end_of_data"
    assert trade["entry_bar"] == final_bar
    assert trade["exit_ts"] == int(df.iloc[final_bar]["ts"])
    assert trade["bars_held"] == 0


def test_breakeven_stop_closes_remaining_parts_in_tp1_candle(monkeypatch):
    import hunter.backtest as backtest

    df = make_candles(125, trend=0.0, noise=0.001, seed=29)
    plan = build_trade_plan("LONG", 100.0, 2.0, {}, Settings(db_path=":memory:"))
    signal_bar = len(df) - 4
    entry_bar = signal_bar + 1
    target_bar = entry_bar + 1

    entry_values = {
        "open": plan.entry_high,
        "high": plan.entry_high + 0.1,
        "low": plan.entry_low,
        "close": plan.entry_high,
    }
    target_values = {
        "open": plan.entry_high,
        "high": plan.tp1 + 0.1,
        "low": plan.entry_high,
        "close": plan.entry_high,
    }
    for column, value in entry_values.items():
        df.iloc[entry_bar, df.columns.get_loc(column)] = value
    for column, value in target_values.items():
        df.iloc[target_bar, df.columns.get_loc(column)] = value

    def fake_setup(data, i, cfg, settings):
        if i == signal_bar:
            return {"direction": "LONG", "plan": plan, "score": 80.0,
                    "state": "CONFIRMED", "signal_bar": i}
        return None

    monkeypatch.setattr(backtest, "_setup_at", fake_setup)
    cfg = BacktestConfig(window=100, fee_bps=0.0, slippage_bps=0.0,
                         max_holding_bars=100, entry_expiry_bars=3)
    result = run_backtest(df, cfg, Settings(db_path=":memory:"))

    assert len(result["trades"]) == 1
    trade = result["trades"][0]
    expected_exit = 0.4 * plan.tp1 + 0.6 * plan.entry_high
    assert trade["exit_ts"] == int(df.iloc[target_bar]["ts"])
    assert trade["bars_held"] == 1
    assert abs(trade["exit_price"] - expected_exit) < 1e-6


def test_stop_exit_uses_adverse_open_when_price_gaps_through_stop(monkeypatch):
    import hunter.backtest as backtest

    df = make_candles(125, trend=0.0, noise=0.001, seed=31)
    plan = build_trade_plan("LONG", 100.0, 2.0, {}, Settings(db_path=":memory:"))
    signal_bar = 120
    entry_bar = signal_bar + 1
    gap_bar = entry_bar + 1
    entry_values = {
        "open": plan.entry_high,
        "high": plan.entry_high + 0.1,
        "low": plan.entry_low,
        "close": plan.entry_high,
    }
    gap_open = plan.stop_loss - 0.5
    gap_values = {
        "open": gap_open,
        "high": plan.stop_loss,
        "low": gap_open - 0.5,
        "close": gap_open - 0.2,
    }
    for column, value in entry_values.items():
        df.iloc[entry_bar, df.columns.get_loc(column)] = value
    for column, value in gap_values.items():
        df.iloc[gap_bar, df.columns.get_loc(column)] = value

    def fake_setup(data, i, cfg, settings):
        if i == signal_bar:
            return {"direction": "LONG", "plan": plan, "score": 80.0,
                    "state": "CONFIRMED", "signal_bar": i}
        return None

    monkeypatch.setattr(backtest, "_setup_at", fake_setup)
    cfg = BacktestConfig(window=100, fee_bps=0.0, slippage_bps=0.0,
                         max_holding_bars=100, entry_expiry_bars=3)
    result = run_backtest(df, cfg, Settings(db_path=":memory:"))

    assert len(result["trades"]) == 1
    trade = result["trades"][0]
    assert trade["exit_ts"] == int(df.iloc[gap_bar]["ts"])
    assert abs(trade["exit_price"] - gap_open) < 1e-6
