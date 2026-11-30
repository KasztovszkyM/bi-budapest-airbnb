"""Előre rögzített ismételt keresztvalidáció és árküszöb-vizsgálat."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, median_absolute_error
from sklearn.model_selection import RepeatedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OrdinalEncoder
from sqlalchemy import text

from .cli import engine
from .source import digest, quote_status, reader
from .train import CATEGORICAL, NUMERIC, OSM


def model(numeric):
    preprocess = ColumnTransformer([
        ("category", make_pipeline(SimpleImputer(strategy="constant", fill_value="Ismeretlen"),
                                   OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)), CATEGORICAL),
        ("number", SimpleImputer(strategy="median", keep_empty_features=True), numeric)])
    return make_pipeline(preprocess, HistGradientBoostingRegressor(
        loss="absolute_error", max_iter=250, max_leaf_nodes=15, learning_rate=0.06,
        l2_regularization=1, categorical_features=[True] * len(CATEGORICAL) + [False] * len(numeric),
        random_state=42))


def dataset(snapshot, folder):
    with engine().connect() as conn:
        expected = conn.scalar(text("SELECT listings_sha256 FROM raw.batch WHERE source_snapshot_date=:day"),
                               {"day": snapshot})
        frame = pd.read_sql(text("""SELECT l.listing_id,l.district,l.room_type,l.accommodates,l.bedrooms,
            l.bathrooms,l.latitude,l.longitude,l.metro_count_1km,l.tourism_count_1km
            FROM raw.listing r JOIN dwh.dim_listing l ON l.listing_id=r.listing_id AND l.snapshot_key=r.batch_key
            JOIN raw.batch b USING(batch_key) WHERE b.source_snapshot_date=:day ORDER BY l.listing_id"""),
            conn, params={"day": snapshot})
    if not expected or digest(folder, "listings") != expected:
        raise ValueError("A listings fájl eltér a snapshot forrásától.")
    records = []
    with reader(folder, "listings") as rows:
        for row in rows:
            if quote_status(row, price_limit=None) == "ok":
                records.append((int(row["id"]), row["property_type"] or "Ismeretlen",
                                float(row["price_quote_price_per_night"])))
    source = pd.DataFrame(records, columns=["listing_id", "property_type", "price_huf"])
    frame = frame.merge(source, on="listing_id", validate="one_to_one").sort_values("listing_id").reset_index(drop=True)
    frame[CATEGORICAL] = frame[CATEGORICAL].fillna("Ismeretlen")
    for col in NUMERIC + OSM:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    return frame


def summarize(y, prediction):
    error = np.abs(y - prediction)
    quantiles = np.quantile(y, [0.5, 0.9, 0.99])
    bands = {}
    for label, mask in [
        ("lower_half", y <= quantiles[0]),
        ("50_to_90_percentile", (y > quantiles[0]) & (y <= quantiles[1])),
        ("90_to_99_percentile", (y > quantiles[1]) & (y <= quantiles[2])),
        ("top_1_percent", y > quantiles[2])]:
        count = int(mask.sum())
        bands[label] = {"count": count, "mae_huf": float(error[mask].mean()) if count else None,
                        "error_share": float(error[mask].sum()/error.sum()) if error.sum() else None}
    return {"n": len(y), "median_price_huf": float(np.median(y)),
            "mae_huf": float(mean_absolute_error(y, prediction)),
            "medae_huf": float(median_absolute_error(y, prediction)),
            "fraction_error_within_10000_huf": float(np.mean(error <= 10000)),
            "price_quantiles_huf": quantiles.tolist(), "bands": bands}


def evaluate(frame):
    ids = frame.listing_id.to_numpy()
    if len(ids) != len(set(ids)):
        raise ValueError("Ismétlődő ingatlanazonosító.")
    splits = list(RepeatedKFold(n_splits=5, n_repeats=3, random_state=20261130).split(frame))
    result = {"protocol": {"split": "RepeatedKFold", "folds": 5, "repeats": 3,
                           "seed": 20261130, "pairing": "azonos ingatlanok minden módszerben",
                           "external_validation": False}, "thresholds": {}}
    for cap in (500_000, 1_000_000, None):
        eligible = (frame.price_huf <= cap).to_numpy() if cap else np.ones(len(frame), dtype=bool)
        predictions = []
        fold_deltas = []
        for fold, (training, test) in enumerate(splits):
            training = training[eligible[training]]
            test = test[eligible[test]]
            fit, hold = frame.iloc[training], frame.iloc[test]
            median = fit.price_huf.median()
            grouped = fit.groupby(["district", "room_type"], dropna=False).price_huf.median()
            group_prediction = grouped.reindex(pd.MultiIndex.from_frame(hold[["district", "room_type"]])).fillna(median).to_numpy()
            outputs = {"median": np.full(len(test), median), "group_median": group_prediction}
            for label, features in (("without_osm", NUMERIC), ("with_osm", NUMERIC + OSM)):
                estimator = model(features)
                estimator.fit(fit[CATEGORICAL + features], fit.price_huf)
                outputs[label] = estimator.predict(hold[CATEGORICAL + features])
            record = hold[["listing_id", "price_huf"]].copy()
            record["repeat"] = fold // 5
            for label, values in outputs.items():
                record[label] = values
            predictions.append(record)
            fold_deltas.append(float(np.mean(np.abs(hold.price_huf-outputs["without_osm"])
                                              - np.abs(hold.price_huf-outputs["with_osm"]))))
        rows = pd.concat(predictions, ignore_index=True)
        per_listing = rows.groupby("listing_id", sort=True).apply(
            lambda group: np.mean(np.abs(group.price_huf-group.without_osm) -
                                  np.abs(group.price_huf-group.with_osm)), include_groups=False).to_numpy()
        rng = np.random.default_rng(20261130)
        boot = np.array([rng.choice(per_listing, size=len(per_listing), replace=True).mean() for _ in range(2000)])
        metrics = {label: summarize(rows.price_huf.to_numpy(), rows[label].to_numpy())
                   for label in ("median", "group_median", "without_osm", "with_osm")}
        result["thresholds"][str(cap) if cap else "no_limit"] = {
            "unique_listings": int(eligible.sum()), "metrics": metrics, "paired_osm_improvement_huf":
            {"mean": float(per_listing.mean()), "bootstrap_95_percent": np.quantile(boot, [0.025, 0.975]).tolist(),
             "fold_differences": fold_deltas}}
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot-date", required=True)
    parser.add_argument("--input-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/validation.json"))
    args = parser.parse_args()
    frame = dataset(args.snapshot_date, args.input_dir)
    report = evaluate(frame)
    report["snapshot"] = args.snapshot_date
    report["listings_sha256"] = digest(args.input_dir, "listings")
    report["validation_script_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
