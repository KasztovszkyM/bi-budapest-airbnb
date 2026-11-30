CREATE TABLE IF NOT EXISTS dwh.price_predictions (
 snapshot date NOT NULL, listing_id bigint NOT NULL, model_version text NOT NULL,
 actual_huf numeric NOT NULL, predicted_huf numeric NOT NULL,
 PRIMARY KEY (snapshot,listing_id,model_version)
);
CREATE OR REPLACE VIEW reporting.predictions AS
SELECT p.snapshot::text AS snapshot,l.district,l.room_type,l.accommodates,
 p.actual_huf,p.predicted_huf,abs(p.actual_huf-p.predicted_huf) AS absolute_error_huf,
 l.accommodates::text AS capacity_filter
FROM dwh.price_predictions p JOIN dwh.dim_snapshot s ON s.source_snapshot_date=p.snapshot
JOIN dwh.dim_listing l ON l.listing_id=p.listing_id AND l.snapshot_key=s.snapshot_key;
