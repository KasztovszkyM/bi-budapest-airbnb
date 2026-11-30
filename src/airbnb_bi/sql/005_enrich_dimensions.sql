WITH counts AS (
 SELECT l.listing_key,
  CASE WHEN l.latitude IS NOT NULL AND l.longitude IS NOT NULL THEN near.metro END AS metro,
  CASE WHEN l.latitude IS NOT NULL AND l.longitude IS NOT NULL THEN near.tourism END AS tourism
 FROM dwh.dim_listing l
 JOIN raw.listing r ON r.listing_id=l.listing_id AND r.batch_key=:batch AND l.snapshot_key=r.batch_key
 CROSS JOIN LATERAL (
  SELECT count(*) FILTER (WHERE p.metro) AS metro, count(*) FILTER (WHERE p.tourism) AS tourism
  FROM stage.osm_poi p WHERE p.batch_key=r.batch_key
   AND p.latitude BETWEEN l.latitude-degrees(1.0/6371) AND l.latitude+degrees(1.0/6371)
   AND sin(radians(p.latitude-l.latitude)/2)^2
     + cos(radians(l.latitude))*cos(radians(p.latitude))*sin(radians(p.longitude-l.longitude)/2)^2
     <= sin(1.0/(2*6371))^2
 ) near
 WHERE EXISTS (SELECT 1 FROM stage.osm_poi WHERE batch_key=:batch)
)
UPDATE dwh.dim_listing d SET metro_count_1km=c.metro,tourism_count_1km=c.tourism
FROM counts c WHERE c.listing_key=d.listing_key
 AND (d.metro_count_1km,d.tourism_count_1km) IS DISTINCT FROM (c.metro,c.tourism);

WITH dates AS (
 SELECT d.date_key,h.day IS NOT NULL AS is_holiday,h.local_name,s.url
 FROM dwh.dim_date d JOIN stage.holiday_year y ON y.year=d.year AND y.batch_key=:batch
 JOIN raw.external_source s USING (batch_key,source_key)
 LEFT JOIN stage.public_holiday h ON h.batch_key=y.batch_key AND h.day=d.date_key
)
UPDATE dwh.dim_date d SET is_hungarian_public_holiday=x.is_holiday,
 holiday_name=x.local_name, holiday_source=x.url FROM dates x WHERE x.date_key=d.date_key
 AND (d.is_hungarian_public_holiday,d.holiday_name,d.holiday_source)
 IS DISTINCT FROM (x.is_holiday,x.local_name,x.url);
