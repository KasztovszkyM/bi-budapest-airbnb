ALTER TABLE dwh.dim_listing ADD COLUMN IF NOT EXISTS snapshot_key bigint REFERENCES dwh.dim_snapshot;
UPDATE dwh.dim_listing SET snapshot_key=(SELECT min(snapshot_key) FROM dwh.dim_snapshot)
 WHERE snapshot_key IS NULL;
ALTER TABLE dwh.dim_listing ALTER COLUMN snapshot_key SET NOT NULL;
ALTER TABLE dwh.dim_listing DROP CONSTRAINT IF EXISTS dim_listing_listing_id_key;
CREATE UNIQUE INDEX IF NOT EXISTS dim_listing_snapshot_listing ON dwh.dim_listing (snapshot_key,listing_id);
CREATE TABLE IF NOT EXISTS raw.calendar_rejection (
 batch_key bigint NOT NULL REFERENCES raw.batch, listing_id text NOT NULL,
 row_count integer NOT NULL CHECK (row_count > 0), reason text NOT NULL,
 PRIMARY KEY (batch_key,listing_id)
);
