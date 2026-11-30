"""A helyi Metabase-riportok telepítése a projekt riportgyűjteményébe."""
import json
import os
import secrets
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from dotenv import load_dotenv
from psycopg import sql
from sqlalchemy import text

from .cli import engine
from .etl import script

COLLECTION = "Budapest Airbnb – piaci riportok"
DATABASE = "Budapest Airbnb – riportadatok"
ROLE = "airbnb_report_reader"


class Metabase:
    def __init__(self):
        load_dotenv(Path(".env"))
        self.base = f"http://127.0.0.1:{int(os.getenv('METABASE_PORT', 3000))}"
        self.headers = {"Content-Type": "application/json"}

    def api(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.base + "/api/" + path, data=data, headers=self.headers, method=method)
        try:
            with urlopen(req, timeout=180) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except HTTPError as exc:
            # A bejelentkezési és kapcsolatbeállítási kérés titkokat tartalmazhat.
            detail = "" if path in {"setup", "session", "database"} else exc.read().decode()[:1200]
            raise RuntimeError(f"{method} {path} – HTTP {exc.code} {detail}") from None

    def login(self):
        config = Path(".env.metabase")
        load_dotenv(config)
        props = self.api("GET", "session/properties")
        token = None if props.get("has-user-setup") else props.get("setup-token")
        if token and not os.getenv("MB_ADMIN_PASSWORD"):
            with config.open("x", encoding="utf8") as file:
                file.write("MB_ADMIN_EMAIL=admin@airbnb.localhost\nMB_ADMIN_PASSWORD=" + secrets.token_urlsafe(32) + "9aZ!\n")
            load_dotenv(config)
        auth = {"username": os.environ["MB_ADMIN_EMAIL"], "password": os.environ["MB_ADMIN_PASSWORD"]}
        if token:
            self.api("POST", "setup", {"token": token, "user": {"first_name": "Helyi", "last_name": "Admin",
                     "email": auth["username"], "password": auth["password"]},
                     "prefs": {"site_name": "Budapest Airbnb", "allow_tracking": False}})
        self.headers["X-Metabase-Session"] = self.api("POST", "session", auth)["id"]

    def database(self):
        db = next((d for d in self.api("GET", "database")["data"] if d["name"] == DATABASE), None)
        if db and (db["engine"] != "postgres" or db["details"].get("user") != ROLE):
            raise ValueError("A riportkapcsolat neve már foglalt egy másik adatforráshoz.")
        with engine().begin() as conn:
            script(conn, "008_snapshot_history.sql")
            script(conn, "006_reports.sql")
            script(conn, "007_predictions.sql")
            if not db:
                # A jelszó a Metabase saját perzisztens kapcsolatbeállításába kerül.
                password = secrets.token_urlsafe(32)
                with conn.connection.driver_connection.cursor() as cur:
                    cur.execute("SELECT shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s", (ROLE,))
                    existing = cur.fetchone()
                    if existing and existing[0] != COLLECTION:
                        raise ValueError("A PostgreSQL-riportszerep neve foglalt.")
                    verb = sql.SQL("ALTER ROLE") if existing else sql.SQL("CREATE ROLE")
                    cur.execute(sql.SQL("{} {} LOGIN PASSWORD {}").format(verb,
                        sql.Identifier(ROLE), sql.Literal(password)))
            with conn.connection.driver_connection.cursor() as cur:
                cur.execute(sql.SQL("COMMENT ON ROLE {} IS {}").format(sql.Identifier(ROLE), sql.Literal(COLLECTION)))
            conn.execute(text("GRANT USAGE ON SCHEMA reporting TO airbnb_report_reader"))
            conn.execute(text("GRANT SELECT ON ALL TABLES IN SCHEMA reporting TO airbnb_report_reader"))
        if not db:
            db = self.api("POST", "database", {"name": DATABASE, "engine": "postgres",
                "details": {"host": "postgres", "port": 5432, "dbname": "airbnb", "user": ROLE,
                            "password": password, "ssl": False, "schema-filters-type": "inclusion",
                            "schema-filters-patterns": "reporting"}})
        return db["id"]

    def metadata(self, db):
        self.api("POST", f"database/{db}/sync_schema")
        for _ in range(90):
            tables = {t["name"]: t for t in self.api("GET", f"database/{db}/metadata")["tables"]
                      if t["schema"] == "reporting" and t["fields"]}
            if {"listing_market", "availability", "predictions"} <= tables.keys():
                listing_fields = {field["name"] for field in tables["listing_market"]["fields"]}
                if {"bedrooms", "bathrooms", "metro_count_1km", "tourism_count_1km", "capacity_filter",
                    "latitude_grid", "longitude_grid"} <= listing_fields:
                    return tables
            time.sleep(2)
        raise RuntimeError("A Metabase még nem látja a két riportnézetet.")


def install():
    from .report_cards import LABELS, configure
    mb = Metabase()
    mb.login()
    db = mb.database()
    tables = mb.metadata(db)
    for table in tables.values():
        for field in table["fields"]:
            geo_type = {"latitude_grid": "type/Latitude", "longitude_grid": "type/Longitude"}.get(field["name"])
            if geo_type and field.get("semantic_type") != geo_type:
                mb.api("PUT", f"field/{field['id']}", {"semantic_type": geo_type})
            label = LABELS.get(field["name"])
            if label and field["display_name"] != label:
                mb.api("PUT", f"field/{field['id']}", {"display_name": label})
    with engine().connect() as conn:
        snapshot = conn.scalar(text("SELECT max(source_snapshot_date)::text FROM dwh.dim_snapshot"))
    collection = next((c for c in mb.api("GET", "collection") if c["name"] == COLLECTION and not c["archived"]), None)
    if not collection:
        collection = mb.api("POST", "collection", {"name": COLLECTION, "color": "#286F70"})
    for page in configure(mb, db, tables, collection["id"], snapshot):
        print(f"{page['name']}  {mb.base}/dashboard/{page['id']}")


if __name__ == "__main__":
    install()

