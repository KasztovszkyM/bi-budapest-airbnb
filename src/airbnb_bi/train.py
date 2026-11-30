"""Reprodukálható, ingatlanonként elkülönített ajánlatiár-kísérlet."""
import argparse
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OrdinalEncoder
from sqlalchemy import text

from .cli import engine
from .source import digest, reader

SEED = 43
CATEGORICAL = ["district", "room_type", "property_type"]
NUMERIC = ["accommodates", "bedrooms", "bathrooms", "latitude", "longitude"]
OSM = ["metro_count_1km", "tourism_count_1km"]
FEATURES = CATEGORICAL + NUMERIC + OSM


def train(frame):
    if frame.listing_id.duplicated().any():
        raise ValueError("Az ingatlanazonosítók nem egyediek.")
    train_ids, test_ids = train_test_split(frame.listing_id.sort_values().to_numpy(), test_size=0.2, random_state=SEED)
    train = frame.set_index("listing_id").loc[train_ids]
    test = frame.set_index("listing_id").loc[test_ids]
    median = train.price_huf.median()
    baseline_columns = ["district", "room_type"]
    groups = train.groupby(baseline_columns, dropna=False).price_huf.median()
    keys = pd.MultiIndex.from_frame(test[baseline_columns])
    baseline = groups.reindex(keys).fillna(median).to_numpy()
    results = {"overall_median": np.full(len(test), median), "district_room_median": baseline}
    models = {}
    fit_ids, validation_ids = train_test_split(train.index.to_numpy(), test_size=0.25, random_state=42)
    fit, validation = train.loc[fit_ids], train.loc[validation_ids]
    validation_scores = {}
    for label, numeric in (("without_osm", NUMERIC), ("with_osm", NUMERIC + OSM)):
        preprocessing = ColumnTransformer([
            ("categorical", make_pipeline(SimpleImputer(strategy="constant", fill_value="Ismeretlen"),
                                          OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)), CATEGORICAL),
            ("numeric", SimpleImputer(strategy="median", keep_empty_features=True), numeric)])
        model = make_pipeline(preprocessing, HistGradientBoostingRegressor(loss="absolute_error",
                    max_iter=250, max_leaf_nodes=15, learning_rate=0.06, l2_regularization=1,
                    categorical_features=[True] * len(CATEGORICAL) + [False] * len(numeric),
                    random_state=42))
        model.fit(fit[CATEGORICAL + numeric], fit.price_huf)
        validation_scores[label] = float(mean_absolute_error(validation.price_huf,
                                        model.predict(validation[CATEGORICAL + numeric])))
        model.fit(train[CATEGORICAL + numeric], train.price_huf)
        results[label] = model.predict(test[CATEGORICAL + numeric])
        models[label] = model
    scores = {name: float(mean_absolute_error(test.price_huf, values)) for name, values in results.items()}
    predictions = test.reset_index()[["listing_id", "price_huf"]].copy()
    selected = min(validation_scores, key=validation_scores.get)
    predictions["predicted_huf"] = results[selected]
    return models, predictions, scores, validation_scores, selected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot-date", required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts"))
    parser.add_argument("--input-dir", type=Path, default=Path("data/raw"))
    args = parser.parse_args()
    with engine().connect() as conn:
        source_hash = conn.scalar(text("SELECT listings_sha256 FROM raw.batch WHERE source_snapshot_date=:snapshot"),
                                  {"snapshot": args.snapshot_date})
        frame = pd.read_sql(text("""SELECT l.listing_id,l.district,l.room_type,l.accommodates,l.bedrooms,
            l.bathrooms,l.latitude,l.longitude,l.metro_count_1km,l.tourism_count_1km,
            q.quoted_nightly_price AS price_huf
            FROM dwh.fact_price_quote q JOIN dwh.dim_listing l USING(listing_key)
            JOIN dwh.dim_snapshot s USING(snapshot_key)
            WHERE s.source_snapshot_date=:snapshot ORDER BY l.listing_id"""), conn,
            params={"snapshot": args.snapshot_date})
    if not source_hash or digest(args.input_dir, "listings") != source_hash:
        raise ValueError("A listings forrásfájl hash-e eltér a betöltött snapshotétól.")
    with reader(args.input_dir, "listings") as rows:
        if "property_type" not in rows.fieldnames:
            raise ValueError("A property_type mező hiányzik a forrásból.")
        properties = {int(row["id"]): row["property_type"] or None for row in rows}
    frame["property_type"] = frame.listing_id.map(properties)
    if not frame.listing_id.isin(properties).all():
        raise ValueError("A forrásból hiányzik egy betöltött ingatlan.")
    frame[CATEGORICAL] = frame[CATEGORICAL].fillna("Ismeretlen")
    for col in NUMERIC + OSM + ["price_huf"]:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    if len(frame) < 10 or frame.price_huf.isna().any():
        raise ValueError("Nincs elegendő ellenőrzött árajánlat.")
    models, predictions, scores, validation_scores, selected = train(frame)
    version_hash = hashlib.sha256(pd.util.hash_pandas_object(frame, index=False).values.tobytes())
    version_hash.update(Path(__file__).read_bytes())
    version_hash.update(sklearn.__version__.encode())
    version = version_hash.hexdigest()[:16]
    target = args.output_dir / (args.snapshot_date + "-" + version)
    target.mkdir(parents=True, exist_ok=True)
    joblib.dump({"models": models, "features": FEATURES, "seed": SEED, "selected": selected}, target / "model.joblib")
    report = {"snapshot": args.snapshot_date, "version": version, "seed": SEED,
              "scikit_learn_version": sklearn.__version__, "features": FEATURES,
              "train_count": len(frame)-len(predictions), "test_count": len(predictions), "mae_huf": scores,
              "validation_mae_huf": validation_scores, "selected": selected}
    (target / "evaluation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    with engine().begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(260922)"))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS dwh.price_predictions (
            snapshot date NOT NULL, listing_id bigint NOT NULL, model_version text NOT NULL,
            actual_huf numeric NOT NULL, predicted_huf numeric NOT NULL,
            PRIMARY KEY (snapshot,listing_id,model_version))"""))
        conn.execute(text("DELETE FROM dwh.price_predictions WHERE snapshot=:snapshot"),
                     dict(snapshot=args.snapshot_date))
        conn.execute(text("""INSERT INTO dwh.price_predictions VALUES
            (:snapshot,:listing_id,:version,:actual,:predicted)"""),
            [dict(snapshot=args.snapshot_date, version=version, listing_id=int(row.listing_id),
                  actual=float(row.price_huf), predicted=float(row.predicted_huf))
             for row in predictions.itertuples()])
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
