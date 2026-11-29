CREATE TABLE IF NOT EXISTS stage.osm_poi (
 batch_key bigint NOT NULL, source_key text NOT NULL, osm_type text NOT NULL, osm_id bigint NOT NULL,
 latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
 longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
 metro boolean NOT NULL, tourism boolean NOT NULL, CHECK (metro OR tourism),
 PRIMARY KEY (batch_key,osm_type,osm_id),
 FOREIGN KEY (batch_key,source_key) REFERENCES raw.external_source
);
CREATE INDEX IF NOT EXISTS osm_latitude ON stage.osm_poi (batch_key,latitude);

CREATE TABLE IF NOT EXISTS stage.holiday_year (
 batch_key bigint NOT NULL, year integer NOT NULL, source_key text NOT NULL,
 PRIMARY KEY (batch_key,year), FOREIGN KEY (batch_key,source_key) REFERENCES raw.external_source
);
CREATE TABLE IF NOT EXISTS stage.public_holiday (
 batch_key bigint NOT NULL, year integer NOT NULL, day date NOT NULL, local_name text NOT NULL,
 CHECK (year=extract(year FROM day)), PRIMARY KEY (batch_key,day),
 FOREIGN KEY (batch_key,year) REFERENCES stage.holiday_year
);

ALTER TABLE dwh.dim_listing ADD COLUMN IF NOT EXISTS metro_count_1km integer;
ALTER TABLE dwh.dim_listing ADD COLUMN IF NOT EXISTS tourism_count_1km integer;
ALTER TABLE dwh.dim_date ADD COLUMN IF NOT EXISTS is_hungarian_public_holiday boolean;
ALTER TABLE dwh.dim_date ADD COLUMN IF NOT EXISTS holiday_name text;
ALTER TABLE dwh.dim_date ADD COLUMN IF NOT EXISTS holiday_source text;