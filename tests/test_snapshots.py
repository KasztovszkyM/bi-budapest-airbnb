"""Nagy, valós snapshotokra futtatható adattárházi egyeztetés."""
import os

import pytest
from sqlalchemy import text

from airbnb_bi.cli import engine


@pytest.mark.skipif(os.getenv("AIRBNB_TEST_LARGE") != "1", reason="két teljes snapshot szükséges")
def test_snapshot_facts_and_listing_versions():
    with engine().connect() as conn:
        snapshots = conn.execute(text("SELECT snapshot_key FROM dwh.dim_snapshot ORDER BY snapshot_key")).scalars().all()
        assert len(snapshots) >= 2
        for key in snapshots:
            params = {"key": key}
            raw = conn.execute(text("""SELECT count(*),count(*) FILTER (WHERE available='t')
                FROM raw.calendar WHERE batch_key=:key"""), params).one()
            facts = conn.execute(text("""SELECT count(*),sum(available_flag)
                FROM dwh.fact_daily_availability WHERE snapshot_key=:key"""), params).one()
            assert raw == facts
            assert conn.scalar(text("""SELECT count(*) FROM dwh.fact_daily_availability f
                JOIN dwh.dim_listing l USING(listing_key)
                WHERE f.snapshot_key=:key AND l.snapshot_key<>f.snapshot_key"""), params) == 0
            assert conn.scalar(text("""SELECT count(*) FROM dwh.fact_daily_availability f
                JOIN dwh.dim_listing l USING(listing_key)
                LEFT JOIN raw.calendar c ON c.batch_key=f.snapshot_key AND c.listing_id=l.listing_id
                                         AND c.calendar_date=f.date_key::text
                WHERE f.snapshot_key=:key AND (c.listing_id IS NULL OR
                    (c.available='t') IS DISTINCT FROM (f.available_flag=1) OR
                    nullif(c.minimum_nights,'')::integer IS DISTINCT FROM f.minimum_nights OR
                    nullif(c.maximum_nights,'')::integer IS DISTINCT FROM f.maximum_nights)"""), params) == 0
            assert conn.scalar(text("""SELECT count(*) FROM dwh.fact_price_quote f
                JOIN dwh.dim_listing l USING(listing_key)
                JOIN stage.listing s ON s.batch_key=f.snapshot_key AND s.listing_id=l.listing_id
                WHERE f.snapshot_key=:key AND (l.snapshot_key<>f.snapshot_key OR
                    s.price_huf IS DISTINCT FROM f.quoted_nightly_price)"""), params) == 0
            assert conn.scalar(text("""SELECT count(*) FROM stage.listing s
                JOIN dwh.dim_listing l ON l.snapshot_key=s.batch_key AND l.listing_id=s.listing_id
                WHERE s.batch_key=:key AND (s.district,s.room_type,s.accommodates,s.latitude,s.longitude)
                IS DISTINCT FROM (l.district,l.room_type,l.accommodates,l.latitude,l.longitude)"""), params) == 0
