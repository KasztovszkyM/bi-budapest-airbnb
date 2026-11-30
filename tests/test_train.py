import numpy as np
import pandas as pd
import pytest

from airbnb_bi.train import FEATURES, train


def test_split_reproducible_and_no_leakage():
    assert not set(FEATURES) & {"price", "price_huf", "price_quote_total_price", "listing_id"}
    frame = pd.DataFrame([dict(listing_id=i, district="I", room_type="Entire", property_type="Apartment", accommodates=2,
        bedrooms=1, bathrooms=1, latitude=47.5, longitude=19.0, metro_count_1km=1,
        tourism_count_1km=2, price_huf=10000+i*100) for i in range(50)])
    _, first, scores, validation, selected = train(frame)
    _, second, repeated, validation2, selected2 = train(frame.sample(frac=1, random_state=4))
    assert first.listing_id.tolist() == second.listing_id.tolist()
    assert np.allclose(first.predicted_huf, second.predicted_huf)
    assert scores == pytest.approx(repeated)
    assert validation == pytest.approx(validation2)
    assert selected == selected2
    assert len(first) == 10
    with pytest.raises(ValueError, match="egyediek"):
        train(pd.concat([frame, frame.iloc[:1]]))
