CREATE SCHEMA IF NOT EXISTS reporting;

CREATE OR REPLACE VIEW reporting.listing_market AS
SELECT s.source_snapshot_date::text AS snapshot, l.listing_id, l.district, l.room_type,
 l.accommodates, q.quoted_nightly_price AS price_huf,
 CASE WHEN l.metro_count_1km > 0 THEN 'Van metróállomás' WHEN l.metro_count_1km = 0 THEN 'Nincs metróállomás'
      ELSE 'Ismeretlen' END AS metro_area,
 CASE WHEN l.tourism_count_1km > 0 THEN 'Van turisztikai pont' WHEN l.tourism_count_1km = 0 THEN 'Nincs turisztikai pont'
      ELSE 'Ismeretlen' END AS tourism_area,
 l.bedrooms,l.bathrooms,l.metro_count_1km,l.tourism_count_1km,
 l.accommodates::text AS capacity_filter,
 round(l.latitude,2) AS latitude_grid,round(l.longitude,2) AS longitude_grid
FROM raw.listing r JOIN dwh.dim_snapshot s ON s.snapshot_key=r.batch_key
JOIN dwh.dim_listing l ON l.listing_id=r.listing_id AND l.snapshot_key=r.batch_key
LEFT JOIN dwh.fact_price_quote q ON q.snapshot_key=s.snapshot_key AND q.listing_key=l.listing_key;

CREATE OR REPLACE VIEW reporting.availability AS
SELECT f.source_snapshot_date::text AS snapshot, f.district,f.room_type,f.date_key AS day,
 to_char(f.date_key,'YYYY-MM') AS month_label,
 CASE WHEN d.is_weekend THEN 'Hétvége' ELSE 'Hétköznap' END AS day_type,
 CASE WHEN d.is_hungarian_public_holiday THEN 'Ünnepnap' WHEN NOT d.is_hungarian_public_holiday THEN 'Egyéb nap'
      ELSE 'Ismeretlen' END AS holiday_type,
 f.available_days,f.calendar_days
FROM dwh.daily_availability f JOIN dwh.dim_date d USING (date_key);

