import numpy as np
import pandas as pd
import pytest
from sklearn.dummy import DummyRegressor

from airbnb_bi.source import quote_status
from airbnb_bi import validate_model
from airbnb_bi.validate_model import summarize


def test_price_limit_still_requires_valid_currency():
    row = {"price_quote_price_per_night": "1000001", "price_quote_raw":
           '{"quote":{"currency":"USD","raw_price_line_items":[]}}'}
    assert quote_status(row) == "review_price"
    assert quote_status(row, price_limit=None) == "unverified_currency"


def test_error_bands_account_for_all_error():
    y = np.arange(1, 101, dtype=float)
    result = summarize(y, np.zeros(100))
    assert result["mae_huf"] == pytest.approx(50.5)
    assert sum(b["count"] for b in result["bands"].values()) == 100
    assert sum(b["error_share"] for b in result["bands"].values()) == pytest.approx(1)


def test_repeated_folds_keep_comparison_paired(monkeypatch):
    monkeypatch.setattr(validate_model, "model", lambda columns: DummyRegressor(strategy="median"))
    frame = pd.DataFrame([dict(listing_id=i, district="I", room_type="Entire", property_type="Apartment",
        accommodates=2, bedrooms=1, bathrooms=1, latitude=47.5, longitude=19.0,
        metro_count_1km=1, tourism_count_1km=2, price_huf=10000+i*100)
        for i in range(30)])
    result = validate_model.evaluate(frame)
    for threshold in result["thresholds"].values():
        assert threshold["unique_listings"] == 30
        assert threshold["metrics"]["with_osm"]["n"] == 90
        assert threshold["paired_osm_improvement_huf"]["mean"] == 0
