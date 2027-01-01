from hunter.config import SUPPORTED_EXCHANGES, Settings, build_settings
from hunter.exchanges import CLIENT_CLASSES


def test_bingx_is_supported_for_spot_and_swap():
    assert "bingx" in SUPPORTED_EXCHANGES
    assert CLIENT_CLASSES[("bingx", "spot")] == "bingx"
    assert CLIENT_CLASSES[("bingx", "swap")] == "bingx"


def test_bingx_is_the_default_exchange():
    settings = build_settings({})
    assert settings.exchanges == ["bingx"]
    assert settings.market_types == ["spot", "swap"]


def test_bingx_manager_can_be_configured_for_both_products():
    settings = Settings(exchanges=["bingx"], market_types=["spot", "swap"])
    assert settings.exchanges == ["bingx"]
    assert settings.market_types == ["spot", "swap"]

def test_analysis_worker_count_is_bounded():
    assert build_settings({"HUNTER_ANALYSIS_WORKERS": "6"}).analysis_workers == 6
    assert build_settings({"HUNTER_ANALYSIS_WORKERS": "99"}).analysis_workers == 16
    assert build_settings({"HUNTER_ANALYSIS_WORKERS": "0"}).analysis_workers == 1
