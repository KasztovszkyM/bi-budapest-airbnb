"""Mentett grafikus kérdések és dashboardszűrők a Metabase 0.55-höz."""
LABELS = {"snapshot": "Pillanatfelvétel", "district": "Kerület", "room_type": "Szállástípus",
          "month_label": "Hónap", "day_type": "Hétvége / hétköznap", "holiday_type": "Ünnepnap",
          "accommodates": "Férőhely", "day": "Nap", "metro_area": "Metró 1 km-en belül",
          "tourism_area": "Turisztikai pont 1 km-en belül", "capacity_filter": "Férőhely"}
COMMON = ["snapshot", "district", "room_type"]
PRICE = ["medián", "q1", "q3", "ajánlat"]
PAGES = [
    ("Piaci áráttekintés", "listing_market", COMMON + ["capacity_filter"],
     "Az ellenőrzött ajánlati árak forintban, éjszakánként. A kerületi táblázat egy kerületére kattintva a szálláshelyek részletes listájára szűrhetsz. A listát 2000 sor felett szállástípusra és férőhelyre szűkítsd.", [
      ("Ingatlanok száma", "scalar", ["ingatlan"], []),
      ("Medián ajánlati ár (Ft/éj)", "scalar", ["medián"], []),
      ("Árkvartilisek kerületenként (Ft/éj)", "table", PRICE, ["district"]),
      ("Árak szállástípus és férőhely szerint (Ft/éj)", "table", PRICE, ["room_type", "accommodates"]),
      ("Ingatlanok részletei", "table", [], [])]),
    ("Naptári elérhetőség", "availability", COMMON + ["month_label", "day_type", "holiday_type"],
     "A snapshot előretekintő naptára. Az elérhetőnek jelölt ingatlan–napok arányát az előrefoglalási horizont és a házigazdai tiltások is befolyásolják. Kattints egy havi oszlopra a napi részletekhez.", [
      ("Havi elérhetőség (%) – kattints egy hónapra", "bar", ["arány"], ["month_label"]),
      ("Napi elérhetőség (%)", "line", ["arány"], ["day"]),
      ("Napok jellege és elérhetősége", "table", ["elérhető", "nap", "arány"], ["day_type", "holiday_type"])]),
    ("Lokáció és árbecslés", "listing_market", COMMON,
     "Az OSM-objektumok és az ajánlati árak összefüggése. A térkép közelítő koordinátákból készült. A becslések az elkülönített tesztingatlanokra vonatkoznak, a térképállapot eltér a snapshot időpontjától.", [
      ("Ajánlati ár és metróközelség (Ft/éj)", "bar", ["medián"], ["metro_area"]),
      ("Ajánlati ár és turisztikai környezet (Ft/éj)", "bar", ["medián"], ["tourism_area"]),
      ("Kerületi összevetés az 1 km-es körzet szerint", "table", PRICE,
       ["district", "metro_area", "tourism_area"]),
      ("Tesztadatok megfigyelt és becsült ára (Ft/éj)", "table", ["actual", "predicted", "mae"], ["district"]),
      ("Szálláshelyek térbeli koncentrációja", "map", ["ingatlan"], ["latitude_grid", "longitude_grid"])])
]


def configure(mb, db, tables, collection, snapshot):
    items = mb.api("GET", f"collection/{collection}/items")["data"]
    known = {(it["model"], it["name"]): it["id"] for it in items}
    for title, table_name, filters, description, specs in PAGES:
        table = tables[table_name]
        fields = {f["name"]: f for f in table["fields"]}

        def field(key):
            return ["field", fields[key]["id"], None]

        def metric(key):
            if key == "arány":
                expr = ["*", 100, ["/", ["sum", field("available_days")], ["sum", field("calendar_days")]]]
            elif key == "ingatlan":
                expr = ["count"]
            elif key in ("elérhető", "nap"):
                expr = ["sum", field("available_days" if key == "elérhető" else "calendar_days")]
            else:
                price = field("price_huf")
                expr = {"medián": ["median", price], "q1": ["percentile", price, 0.25],
                        "q3": ["percentile", price, 0.75], "ajánlat": ["count", price]}[key]
            labels = {"arány": "Elérhetőség (%)", "ingatlan": "Ingatlanok", "elérhető": "Elérhető ingatlan–nap",
                      "nap": "Összes ingatlan–nap", "medián": "Medián (Ft/éj)", "q1": "Alsó kvartilis (Ft/éj)",
                      "q3": "Felső kvartilis (Ft/éj)", "ajánlat": "Árajánlatok"}
            return ["aggregation-options", expr, {"display-name": labels[key]}]

        params = [{"id": k, "slug": k, "name": LABELS[k], "type": "string/=", "sectionId": "string",
                   "isMultiSelect": False} for k in filters]
        if snapshot:
            params[0]["default"] = [snapshot]
        dashboard = known.get(("dashboard", title))
        if not dashboard:
            dashboard = mb.api("POST", "dashboard", {"name": title, "collection_id": collection})["id"]
        # A legenerált kártyák megőrzik azonosítóikat ismételt telepítéskor.
        old = mb.api("GET", f"dashboard/{dashboard}")["dashcards"]
        placed = {d["card_id"]: d["id"] for d in old}
        note = next((d["id"] for d in old if d["card_id"] is None and
                     d["visualization_settings"].get("virtual_card", {}).get("display") == "text"), -100)
        layout = [{"id": note, "card_id": None, "row": 0, "col": 0, "size_x": 24, "size_y": 2,
                   "visualization_settings": {"text": description, "virtual_card": {"display": "text"}},
                   "parameter_mappings": []}]
        for index, (name, display, measures, groups) in enumerate(specs):
            prediction_card = measures == ["actual", "predicted", "mae"]
            if prediction_card:
                fields = {f["name"]: f for f in tables["predictions"]["fields"]}
                query = {"source-table": tables["predictions"]["id"], "aggregation": [
                    ["aggregation-options", ["avg", field(col)], {"display-name": label}]
                    for col, label in [("actual_huf", "Megfigyelt (Ft/éj)"),
                                       ("predicted_huf", "Becsült (Ft/éj)"), ("absolute_error_huf", "MAE (Ft/éj)")]]}
            else:
                fields = {f["name"]: f for f in table["fields"]}
                query = {"source-table": table["id"]}
                if name == "Ingatlanok részletei":
                    query["fields"] = [field(k) for k in ("listing_id", "district", "room_type",
                        "accommodates", "bedrooms", "bathrooms", "price_huf", "metro_count_1km", "tourism_count_1km")]
                    query["limit"] = 20000
                else:
                    query["aggregation"] = [metric(k) for k in measures]
            if groups:
                query["breakout"] = [field(k) if k != "day" else
                                     ["field", fields[k]["id"], {"temporal-unit": "day"}] for k in groups]
            if display == "map":
                query["filter"] = ["and", ["not-null", field("latitude_grid")],
                                   ["not-null", field("longitude_grid")]]
                query["breakout"] = [["field", fields[k]["id"],
                    {"binning": {"strategy": "bin-width", "bin-width": 0.01}}] for k in groups]
            body = {"name": name, "collection_id": collection, "display": display,
                    "dataset_query": {"type": "query", "database": db, "query": query},
                    "visualization_settings": {}, "description": description}
            if display == "map":
                body["visualization_settings"] = {"map.type": "grid", "map.latitude_column": "latitude_grid",
                                                  "map.longitude_column": "longitude_grid", "map.metric": "count"}
            card = known.get(("card", name))
            saved = mb.api("PUT" if card else "POST", f"card/{card}" if card else "card", body)
            card = saved["id"]
            mappings = [{"parameter_id": k, "card_id": card, "target": ["dimension", field(k)]}
                        for k in filters if not (groups == ["month_label"] and k == "month_label")]
            settings = {}
            if groups == ["month_label"]:
                settings["click_behavior"] = {"type": "crossfilter", "parameterMapping": {"month_label": {
                    "id": "month_label", "source": {"type": "column", "id": "month_label", "name": "month_label"},
                    "target": {"type": "parameter", "id": "month_label"}}}}
            if name == "Árkvartilisek kerületenként (Ft/éj)":
                settings["click_behavior"] = {"type": "crossfilter", "parameterMapping": {"district": {
                    "id": "district", "source": {"type": "column", "id": "district", "name": "district"},
                    "target": {"type": "parameter", "id": "district"}}}}
            half = index < 2 and table_name == "listing_market"
            row = (0 if half else (index-1)*6) if table_name == "listing_market" else index*6
            layout.append({"id": placed.get(card, -index-1), "card_id": card, "row": row + 2,
                           "col": 12*index if half else 0, "size_x": 12 if half else 24, "size_y": 6,
                           "visualization_settings": settings, "parameter_mappings": mappings})
        yield mb.api("PUT", f"dashboard/{dashboard}", {"name": title, "description": description,
                       "parameters": params, "dashcards": layout})

