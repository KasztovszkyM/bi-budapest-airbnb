"""Élő elfogadási próba a telepített helyi Metabase-riportokon."""
import os

import pytest
from sqlalchemy import text

from airbnb_bi.cli import engine
from airbnb_bi.metabase import COLLECTION, Metabase
from airbnb_bi.report_cards import PAGES


@pytest.mark.skipif(os.getenv("AIRBNB_TEST_METABASE") != "1", reason="helyi Metabase szükséges")
def test_dashboard_queries_and_filters():
    mb = Metabase()
    mb.login()
    collection = next(c for c in mb.api("GET", "collection") if c["name"] == COLLECTION)
    items = mb.api("GET", f"collection/{collection['id']}/items")["data"]
    dashboards = {i["name"]: i["id"] for i in items if i["model"] == "dashboard"}

    with engine().connect() as conn:
        snapshot, district = conn.execute(text("""SELECT s.source_snapshot_date::text,l.district
            FROM dwh.fact_daily_availability f JOIN dwh.dim_snapshot s USING (snapshot_key)
            JOIN dwh.dim_listing l USING (listing_key) WHERE l.district IS NOT NULL LIMIT 1""")).one()
        month = conn.scalar(text("SELECT to_char(min(date_key),'YYYY-MM') FROM dwh.fact_daily_availability"))
        expected = conn.execute(text("""SELECT f.date_key,100.0*avg(f.available_flag)
            FROM dwh.fact_daily_availability f JOIN dwh.dim_listing l USING (listing_key)
            JOIN dwh.dim_snapshot s USING (snapshot_key)
            WHERE s.source_snapshot_date::text=:snapshot AND district=:district
             AND to_char(date_key,'YYYY-MM')=:month GROUP BY f.date_key ORDER BY f.date_key"""),
            dict(snapshot=snapshot, district=district, month=month)).all()
        expected_listings = conn.scalar(text("""SELECT count(*) FROM raw.listing r
            JOIN dwh.dim_listing l USING (listing_id) JOIN dwh.dim_snapshot s ON s.snapshot_key=r.batch_key
            WHERE s.source_snapshot_date::text=:snapshot AND district=:district"""),
            dict(snapshot=snapshot, district=district))

    for title, _, _, _, specs in PAGES:
        dashboard = mb.api("GET", f"dashboard/{dashboards[title]}")
        cards = {c["card"]["name"]: c for c in dashboard["dashcards"] if c["card_id"]}
        for name, _, _, groups in specs:
            card = cards[name]
            values = {"snapshot": snapshot, "district": district, "month_label": month}
            params = [{"id": p["parameter_id"], "type": "string/=", "value": [values[p["parameter_id"]]],
                       "target": p["target"]} for p in card["parameter_mappings"] if p["parameter_id"] in values]
            response = mb.api("POST", f"dashboard/{dashboard['id']}/dashcard/{card['id']}/card/{card['card_id']}/query",
                              {"parameters": params})
            assert response["status"] == "completed", (name, response.get("error"))
            rows = response["data"]["rows"]
            if groups == ["day"]:
                assert [r[0][:10] for r in rows] == [str(d) for d, _ in expected]
                assert [r[1] for r in rows] == pytest.approx([float(v) for _, v in expected])
            if name == "Ingatlanok száma":
                assert rows == [[expected_listings]]
            if name == "Ingatlanok részletei":
                assert len(rows) == expected_listings
                assert all(row[1] == district for row in rows)
                assert len({row[0] for row in rows}) == expected_listings
                if rows and rows[0][3] is not None:
                    capacity = str(rows[0][3])
                    mapping = next(p for p in card["parameter_mappings"] if p["parameter_id"] == "capacity_filter")
                    capacity_param = {"id": "capacity_filter", "type": "string/=", "value": [capacity],
                                      "target": mapping["target"]}
                    filtered = mb.api("POST", f"dashboard/{dashboard['id']}/dashcard/{card['id']}/card/{card['card_id']}/query",
                                      {"parameters": params + [capacity_param]})
                    assert filtered["status"] == "completed"
                    assert filtered["data"]["rows"]
                    assert all(str(row[3]) == capacity for row in filtered["data"]["rows"])
            if name == "Árkvartilisek kerületenként (Ft/éj)" and title == "Piaci áráttekintés":
                assert card["visualization_settings"]["click_behavior"]["parameterMapping"]["district"]["target"]["id"] == "district"

