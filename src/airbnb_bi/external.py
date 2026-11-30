"""A külső forrásválaszok beszerzése, ellenőrzése és verziózása."""
import hashlib
import json
import os
import tempfile
import time
from datetime import date, datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from sqlalchemy import text

from .etl import batch_for

OVERPASS = "https://overpass-api.de/api/interpreter"
QUERY = """[out:json][timeout:60];
area["ISO3166-2"="HU-BU"]["boundary"="administrative"]->.city;
(nwr["railway"="station"]["station"="subway"](area.city);
 nwr["tourism"~"^(attraction|museum|gallery|viewpoint)$"](area.city););
out center;"""


def download(url, data=None):
    request = Request(url, data=data, headers={"User-Agent": "Budapest-Airbnb-BI/0.1"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=90) as response:
                return response.read()
        except (HTTPError, URLError, TimeoutError) as exc:
            if isinstance(exc, HTTPError) and exc.code not in (429, 500, 502, 503, 504):
                raise
            if attempt == 2:
                raise RuntimeError(f"A külső forrás három kísérlettel sem elérhető: {url}") from exc
            time.sleep(2 ** attempt)


def osm_points(payload):
    if not isinstance(payload, dict) or payload.get("remark") or not payload.get("elements"):
        raise ValueError("Hiányzó vagy részleges Overpass-válasz.")
    points = {}
    for item in payload["elements"]:
        point = item.get("center", item)
        if (item["type"] not in ("node", "way", "relation") or not isinstance(item["id"], int)
                or not -90 <= point["lat"] <= 90 or not -180 <= point["lon"] <= 180):
            raise ValueError("Hibás OSM-objektum.")
        tags = item["tags"]
        metro = tags.get("railway") == "station" and tags.get("station") == "subway"
        tourism = tags.get("tourism") in {"attraction", "museum", "gallery", "viewpoint"}
        if not (metro or tourism):
            raise ValueError("A válaszban a lekérdezésnek nem megfelelő OSM-címke szerepel.")
        key = (item["type"], item["id"])
        row = dict(kind=key[0], id=key[1], lat=point["lat"], lon=point["lon"], metro=metro, tourism=tourism)
        if key in points and points[key] != row:
            raise ValueError("Ellentmondó OSM-objektumok azonos kulccsal.")
        points[key] = row
    return list(points.values())


def public_holidays(payload, year):
    if not isinstance(payload, list) or not payload:
        raise ValueError("Hiányos ünnepnaptár.")
    names = {}
    for item in payload:
        if (item["countryCode"] != "HU" or date.fromisoformat(item["date"]).year != year
                or not item["localName"].strip() or not isinstance(item["types"], list)
                or not isinstance(item["global"], bool)):
            raise ValueError("Hibás magyar ünnepnaptár.")
        if item["global"] and "Public" in item["types"]:
            names.setdefault(date.fromisoformat(item["date"]), set()).add(item["localName"].strip())
    return [dict(day=day, name=" / ".join(sorted(labels))) for day, labels in names.items()]


def capture(conn, key, folder, name, url, data, validate, offline):
    path = folder / f"{name}.json"
    previous = conn.execute(text("""SELECT sha256 FROM raw.external_source
        WHERE batch_key=:key AND source_key=:name"""), dict(key=key, name=name)).scalar_one_or_none()
    cached = path.is_file()
    if not cached and (offline or previous):
        raise ValueError(f"Hiányzó cache-fájl: {path}")
    body = path.read_bytes() if cached else download(url, data)
    sha = hashlib.sha256(body).hexdigest()
    if previous and previous != sha:
        raise ValueError(f"A regisztrált cache megváltozott: {name}")
    payload = json.loads(body)
    rows = validate(payload)
    count = len(payload["elements"] if isinstance(payload, dict) else payload)
    if not cached:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
            tmp.write(body)
        os.replace(tmp.name, path)
    origin = conn.execute(text("""SELECT url,request_body,cache_time FROM raw.external_source
        WHERE source_key=:name AND sha256=:sha ORDER BY registered_at LIMIT 1"""),
        dict(name=name, sha=sha)).mappings().first() if cached else None
    conn.execute(text("""INSERT INTO raw.external_source
        (batch_key,source_key,url,request_body,sha256,records,cache_time)
        VALUES (:key,:name,:url,:request,:sha,:count,:stamp) ON CONFLICT DO NOTHING"""),
        dict(key=key, name=name, url=origin["url"] if origin else url,
             request=origin["request_body"] if origin else data.decode() if data else None, sha=sha,
             count=count, stamp=origin["cache_time"] if origin else
             datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)))
    return count, rows


def ingest_osm(conn, snapshot, cache, offline):
    key = batch_for(conn, snapshot)["batch_key"]
    source = "osm-budapest-v1"
    endpoint = os.environ.get("OVERPASS_URL", OVERPASS)
    count, points = capture(conn, key, cache / snapshot.isoformat(), source, endpoint,
                            urlencode({"data": QUERY}).encode(), osm_points, offline)
    conn.execute(text("""INSERT INTO stage.osm_poi
        (batch_key,source_key,osm_type,osm_id,latitude,longitude,metro,tourism)
        VALUES (:batch,:source,:kind,:id,:lat,:lon,:metro,:tourism) ON CONFLICT DO NOTHING"""),
        [dict(point, batch=key, source=source) for point in points])
    return count


def ingest_holidays(conn, snapshot, cache, offline):
    batch = batch_for(conn, snapshot)
    if not batch["calendar_sha256"] or batch["calendar_pending"]:
        raise ValueError("A dátumtartományhoz kész naptárbetöltés szükséges.")
    key = batch["batch_key"]
    years = conn.execute(text("""SELECT DISTINCT extract(year FROM day)::integer FROM (
        SELECT DISTINCT day FROM stage.calendar WHERE batch_key=:k
        UNION SELECT checkin FROM stage.listing WHERE batch_key=:k
        UNION SELECT checkout FROM stage.listing WHERE batch_key=:k) dates WHERE day IS NOT NULL
        ORDER BY 1"""), {"k": key}).scalars().all()
    counts = {}
    for year in years:
        source = f"holidays-HU-{year}"
        counts[year], holidays = capture(conn, key, cache / snapshot.isoformat(), source,
                                         f"https://date.nager.at/api/v3/PublicHolidays/{year}/HU", None,
                                         lambda payload: public_holidays(payload, year), offline)
        conn.execute(text("""INSERT INTO stage.holiday_year (batch_key,year,source_key)
            VALUES (:batch,:year,:source) ON CONFLICT DO NOTHING"""), dict(batch=key, year=year, source=source))
        if holidays:
            conn.execute(text("""INSERT INTO stage.public_holiday (batch_key,year,day,local_name)
                VALUES (:batch,:year,:day,:name) ON CONFLICT DO NOTHING"""),
                [dict(holiday, batch=key, year=year) for holiday in holidays])
    return counts

