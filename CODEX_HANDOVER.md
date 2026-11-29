# CODEX HANDOVER — Budapest Airbnb Market Intelligence

**Állapot:** 2026-11-23 — fejlesztés indítása előtt.  
**Nyelv:** a dokumentáció, a felhasználói feliratok és a Codexszel folytatott kommunikáció magyarul legyen; a kód, az adatbázisnevek és a commitüzenetek angolul is lehetnek.  
**Szerep:** te vagy a projekt technikai implementációs partnere. Haladj kis, tesztelhető lépésekben, és minden változás előtt ellenőrizd a meglévő állományokat.

## 0. Rövid megbízás Codexnek

Hozz létre **reprodukálható, ingyenes, helyben futtatható üzleti intelligencia rendszert**, amely a budapesti Inside Airbnb-adatokat OpenStreetMap-pontokkal és magyar ünnepnapokkal kapcsolja össze. A végeredmény: **Python ETL + PostgreSQL RAW/STAGE/DWH + Metabase dashboardok + Scikit-learn alapú piaci ajánlatiár-becslés**.

**Elsődleges elv:** jól demonstrálható, korrekt BI-projekt; **nem** nagyvállalati infrastruktúra, nem új webalkalmazás, és nem foglaltság-/bevétel-előrejelző termék. A projektet munka mellett fejlesztik; ne vezess be csak a technológiai látvány kedvéért új függőségeket vagy szolgáltatásokat.

### Fontos működési szabályok

1. **Először olvasd el** ezt a handovert, a legutolsó specifikációt és a csatolt **BME Üzleti Intelligencia előadásdiákat**. A diák is a Codex kontextusában lesznek; konkrétan támaszkodj rájuk tervezéskor. Ha fizikailag nem látsz egy fájlt, ezt jelezd, és ne állítsd, hogy elolvastad.
2. A specifikáció lehet régebbi szerkesztési verzió: **a tényleges CSV-séma és az alábbi, adatokból ellenőrzött megállapítások felülírják az elavult megfogalmazásokat** (például „calendar napi ár”). Az érdemi eltéréseket dokumentáld.
3. Fázisonként dolgozz: **először minimális működő vertikális szelet (MVP)**, majd a teljes adatmennyiség, külső API-k, riportok, ML.
4. Kódold a valódi adatellenőrzéseket; ne gyárts hiányzó napi árakat, foglalásokat, árbevételt vagy több pillanatfelvételt. Ne használj szintetikus adatot a végső üzleti elemzésben.
5. Egyes feladatokban a BME-diák több alternatívát is bemutatnak; **a jelenlegi, egyszerű stack a végleges döntés**, a diákat szakmai alapként használd, ne próbálj minden bemutatott eszközt integrálni.
6. A repo ne tartalmazzon személyes azonosítókat, jelszavakat, API-tokeneket, nagyméretű nyers adatokat vagy hostok személyes adatait. `.env.example` legyen, `.env` gitignore-ban.

## 1. Feladat és üzleti érték

**Ajánlott cím:** *Budapest Airbnb Market Intelligence — Ingatlanárbecslés és szezonális elérhetőség elemzése*.

**Célközönség:** budapesti rövid távú szálláshelyek üzemeltetője / piaci elemző. **Valós kérdések:**

- Hogyan alakul a **meghirdetett ajánlati árak** eloszlása kerület, szállástípus és férőhelyszám szerint?
- Hogyan függ össze az ajánlati árszint a **metró-/látványosságközelséggel**, hasonló ingatlanok összevetésében?
- Mely napokon/hónapokban mekkora az adott pillanatfelvételben a **foglalhatónak jelölt kínálat**?
- Megbecsülhető-e egy adott jellemzőkkel rendelkező ingatlan **piaci ajánlati ára**, és jobb-e a modell egy egyszerű baseline-nál?

**Nem állítható:** tényleges foglalások, tényleges foglaltság, realizált árbevétel, optimális profitmaximalizáló ár, vagy megbízható napi áridősoros jövő-előrejelzés.

## 2. A rendelkezésre álló, TÉNYLEGESEN ellenőrzött forrásadatok

A felhasználó már letöltötte és csatolta:

- `listings.csv.gz` — Inside Airbnb, Budapest, **2026. szeptember 21. körüli snapshot**; részletes ingatlanadatok.
- `calendar.csv.gz` — ugyanazon adatcsomag napi elérhetőségi rekordjai.

A feltöltött fájlokból az alábbi adatokat a handover készítésekor újra ellenőriztük:

| Jellemző | Megfigyelt érték |
|---|---|
| `listings.csv.gz` | **11 240 sor, 90 oszlop**, 11 240 különböző `id` |
| `calendar.csv.gz` | **4 102 602 sor**, 11 240 különböző `listing_id` |
| Calendar időtartomány | **2026-09-22 – 2027-09-28** |
| Calendar oszlopai | **`listing_id,date,available,minimum_nights,maximum_nights`** |
| Calendar napi `price` | **NINCS** |
| Calendar összetett `(listing_id,date)` duplikátum | **0** a feltöltött állományban |
| Calendar `listing_id` kulcshiba a listingshez képest | **0** |
| Calendar `available` | `t`: **1 927 829**; `f`: **2 174 773** |
| Listings `price` nem null | **10 117** |
| Listings `price_quote_price_per_night` nem null, pozitív | **10 113** |
| Listings földrajzi koordináták | `latitude`, `longitude` mind a 11 240 ingatlannál kitöltött |
| Egyedi scrape ID | `scrape_id = 20260921222910` minden listings sornál |

### Kritikus adatértelmezési szabályok

- **A `calendar.csv.gz` NEM tartalmaz árakat.** Kizárólag elérhetőséget (`available` = `t`/`f`) és minimum/maximum tartózkodást. **Tilos** az egyszeri `listings.price` értéket 365 napra sokszorosítani és „napi megfigyelt árként” riportálni.
- A `listings.csv.gz`-ben: `price` formátuma pl. `"$35,109.00"`, de a `price_quote_raw` JSON `raw_price_line_items` mezőjében a felirat például `"Ft 35,109.00"` (a JSON `currency` mezője null is lehet). A `price_quote_price_per_night` numerikus mező is létezik. **Pénznem-ellenőrzés kötelező**; ne feltételezd a `$` alapján, hogy USD, és **ne vezess be automatikusan MNB-árfolyam integrációt**.
- Van `price_quote_checkin_date`, `price_quote_checkout_date`, `price_quote_total_price`, `price_quote_price_per_night`, `price_quote_raw`: az ár **egy kiválasztott időintervallumra vonatkozó ajánlat**, nem egész éves napi áridősor. Az ajánlati dátumok nem egyenletesen fedik le az évet; ebből ne rajzolj hamis „szezonális ártrendeket”.
- Az `available = f` **NEM bizonyítja**, hogy a napot valaki lefoglalta; a szállásadó le is tilthatta. Mutató neve: **naptári elérhetőségi arány**, soha nem „foglaltság”.
- Az elérhetőségi görbe egy adott pillanatfelvétel jövőbe tekintő naptára; a távolabbi dátumok nagyobb/el­térő foglalhatóságát az **előrefoglalási horizont** torzíthatja. Külön látszódjon a snapshot dátuma.
- A koordináták nem feltétlenül pontos ingatlancímek (adatvédelmi eltolás lehetséges). OSM-ből **közelítő 1 km-es körzetmutatókat** számolj, ne pontos gyalogos utat / távolsággaranciát.
- Az Inside Airbnb kiinduló adata **nyilvános kutatási állomány**, nem fizetős Airbnb API. Jelen projektben ne próbálj Airbnb scrapinget írni.
- A nyers fájlokat **változatlanul tartsd meg**, naplózd a forrást, snapshotot és állományhash-t.

**Adatminőségi megjegyzés:** a korábbi megbeszélésben többféle előzetes modellhiba / kerületi árszám is elhangzott. **Ezeket ne másold át dokumentált, reprodukálható kísérlet nélkül.** A modellmetrikák kizárólag a repóban futtatható értékelésből származzanak.

## 3. Jóváhagyott scope és stack

| Terület | Megoldás |
|---|---|
| Elsődleges adat | Inside Airbnb `listings.csv.gz`, `calendar.csv.gz` |
| Külső földrajzi adat | OpenStreetMap / **Overpass API** (csak metrómegállók és turisztikai POI-k) |
| Külső naptáradat | **Nager.Date** REST API (magyar ünnepnapok) |
| ETL | **Python**, `pandas`, `SQLAlchemy` és PostgreSQL-kompatibilis betöltés; moduláris script/jobok |
| Adattárolás | **PostgreSQL**, `raw`, `stage`, `dwh` sémák |
| Riport | **Metabase** ingyenes, self-hosted kiadás |
| ML | **scikit-learn**, egyszerű regresszió + baseline + MAE |
| Infrastruktúra | **Docker Compose**, helyi futtatás |
| Minőség / workflow | `pytest`, strukturált logging, Git, `.env.example` |

**Nem része** az MVP-nek és a vállalt kötelező terjedelemnek: MNB, devizakonverzió, reviews/NLP, PostGIS, saját frontend, Streamlit, fizetős felhő, Airflow/Dagster/Prefect, bonyolult ML-modellek, ütemezett napi adatgyűjtés. A diákban szereplő `dlt`/`dbt` eszközök opcionálisak, de ne telepítsd őket indok nélkül. **Öt logikai ETL-job** megvalósítható önálló, paraméterezett és tesztelt Python-feladatként, orchestration framework nélkül.

## 4. Adattárház — szándékolt modell és szemantika

A két ténytábla miatt ez **közös dimenziójú, két ténytáblás dimenzionális modell / galaxis-séma** (nem egyetlen klasszikus csillagséma).

**Dimenziók:**

- `dwh.dim_listing`: `listing_key` surrogate PK; természetes azonosító `listing_id`; kerület, szállástípus, férőhelyek, háló-/fürdőszobák, lat/lon, OSM POI-számok. MVP-ben az első snapshothoz elegendő SCD Type 1; későbbi snapshotoknál az attribútumváltozást külön meg kell tervezni.
- `dwh.dim_date`: `date_key`, valódi dátum, év/hónap/nap, hét napja, hétvége, `is_hungarian_public_holiday` (+ holiday name forrással). A magyar áthelyezett munkanapok teljes kezelése nem vállalás.
- `dwh.dim_snapshot`: `snapshot_key`, `source_snapshot_date`, `scrape_id`, forrásazonosító, betöltés ideje, file SHA-256.

**Ténytáblák és szemcsézettség (grain):**

1. `dwh.fact_daily_availability`: **1 sor = (`listing`, `calendar_date`, `source_snapshot`)**. Mértékek: `available_flag` (0/1), `minimum_nights`, `maximum_nights`. Az aggregált elérhetőségi arány: `SUM(available_flag) / COUNT(*)` a megfelelő szűrések mellett; mindig snapshotonként értelmezve. Egyediségi kulcs: (`listing_key`, `date_key`, `snapshot_key`).
2. `dwh.fact_price_quote`: **1 sor = egy listings-sorból származó árajánlat az adott snapshotban**, az eredeti forrásban jellemzően egy ingatlanra egy ajánlat. `listing_key`, `snapshot_key`, `checkin_date_key` és `checkout_date_key` (ha van), `quoted_nightly_price`, opcionális idézett ár megfigyelési metaadat. Ne használd napi elérhetőségi ténytáblaként. MVP-egyediségi feltétel: (`listing_key`, `snapshot_key`) az aktuális forrásadat alapján; általánosítás csak a többes ajánlatot is kezelő forrás esetén.

**Fontos:** soha ne `JOIN`-old egymáshoz soronként a két ténytáblát úgy, hogy a quote ára minden naptári napon megsokszorozódjon. A riportok külön aggregációt / SQL view-t használjanak; egymással csak közös dimenziók szerinti, megfelelő szintre aggregált mutatókat hasonlítsanak össze.

**RAW–STAGE–DWH követelmény:** a PostgreSQL-ben ténylegesen különüljenek el a `raw`, `stage`, `dwh` sémák. A `raw` lehet eredeti értékeket megőrző, betöltési batchhez kötött nyers tábla + ingesztiós metaadat, a `stage` típusos és validált, a `dwh` analitikus modell. A `.gz` forrásfájlok is maradjanak meg külön `data/raw/` könyvtárban, de ne kerüljenek Gitbe. Nagy naptárt darabolva / PostgreSQL `COPY`-val töltsd, ne `iterrows()` ciklussal.

## 5. Pontosan öt ETL-job

Mindegyik legyen **idempotens**, külön futtatható, naplózott, hibakezeléssel és lehetőség szerint konfigurálható paraméterekkel (`--snapshot-date`, `--input-dir`, `--limit-listings` vagy `--sample`, `--poi-radius-km`).

1. **`ingest_listings`** — Inside Airbnb listings: nyers betöltés, adatverzió, ár/ajánlati mezők és kulcsok előzetes validációja.
2. **`ingest_calendar`** — 4,1 milliós calendar állomány streaming/chunkos betöltése; `t`/`f` → boolean, dátum és tartózkodási korlátok; **NINCS árbetöltés**.
3. **`ingest_osm`** — Overpass API-n keresztül budapesti metróállomások és turisztikai POI-k lekérése (ellenőrzött címkék, deduplikáció, helyi cache). Listing szinten 1 km-es **közelítő** körzetenkénti objektumszám. Cache esetén offline is újrafuttatható legyen a feldolgozás. Ha az API ideiglenesen nem érhető el, álljon le értelmes hibaüzenettel, ne találjon ki POI-adatot.
4. **`ingest_holidays`** — Nager.Date magyar ünnepnapok letöltése a dátumtartomány éveire; cache, időtartomány és deduplikálás; dátumdimenzióhoz kapcsolás.
5. **`build_dwh`** — RAW → STAGE tisztítás / gazdagítás → dimenziók, két ténytábla, ellenőrzések és szükséges BI-view-k létrehozása; megismételt futtatás ne duplikáljon rekordokat.

A teljes pipeline logikai sorrendje legyen ellenőrizhető; alapszinten egy Python CLI is megfelel. A napló tartalmazza a batch ID-t, rekorddarabszámokat, érvénytelen rekordokat, kezdés/vég státuszát. A `run-all` egymás után hívhatja a jobokat.

## 6. Három Metabase riportoldal

1. **Piaci áráttekintés:** ingatlanok száma, medián ajánlati ár, árkvartilisek; kerület, `room_type`, férőhelyszám szerinti összehasonlítás; a `fact_price_quote`-ra támaszkodjon.
2. **Naptári elérhetőség:** napi/havi `available_flag` arány, hétvége, magyar ünnepnap, kerület, `room_type`, snapshot-szűrők. **Nem foglaltság.** Lefúrás hónapról napra.
3. **Lokáció és predikció:** árkülönbségek POI-közelség / kerület szerint; megfigyelt vs. becsült ajánlati ár csoportszinten, hibamutató. Ne állíts okozatiságot a korrelációból.

Legalább egy **valóban működő dashboard-szűrést és lefúrást a fejlesztés elején** próbálj ki a Metabase grafikus kérdéskészítőjével. A Metabase-funkciók részletes viselkedése verziófüggő, ellenőrizd telepítéskor.

## 7. Árbecslő ML — módszertani minimum

- **Target:** `price_quote_price_per_night` (a forrásérték és valuta validálása után); nem tényleges bevétel és nem naptári jövőbeli „daily price”.
- **Alap feature-ök:** kerület, room/property type, accommodates, bedrooms, bathrooms, esetleg lat/lon és OSM-körzetmutatók. A quote dátum csak módszertanilag indokolt kiegészítő lehet, mivel a mintában erősen koncentrált.
- **Tilos target leakage:** `price`, `price_quote_total_price`, a célár bármely más reprezentációja; közvetlen, árból számolt jellemző; utólagos becsült bevétel/foglaltság, ha az alkalmazás pillanatában nem lenne ismert.
- **Split:** tanító-/tesztingatlanok elkülönítése `listing_id` szerint, rögzített random seed. A keresztmetszeti becslés **nem** időbeli forecasting. Ha több snapshotot szerzel később, kerüld az ingatlanok train/test átszivárgását.
- **Modellek:** egyszerű baseline (összmedián, majd kerület + szállástípus medián), és **egy** átlátható regressziós modell (`HistGradientBoostingRegressor` megfelelő előfeldolgozással, vagy RandomForest/egyéb egyszerű megoldás). Nem szükséges Prophet vagy LSTM.
- **Metric:** MAE Ft-ban, opcionálisan MedAE és szegmensenkénti MAE. Modellek összehasonlítása **ugyanazon teszthalmazon**; egyes feature-ök hozzáadott értékét (pl. OSM) ablációval ellenőrizd.
- **Output:** verziózott model artifact, értékelési JSON/CSV és DWH `mart`/`predictions` tábla vagy view a dashboardhoz; a tényleges és prediktált ár külön oszlop legyen.

## 8. Automatizált tesztek és adatminőség

Minimum `pytest` / SQL ellenőrzések:

- listings `id` egyedi és nem null; calendar `(listing_id,date)` egyedi az adott snapshotban;
- minden calendar `listing_id` szerepel a listingsben vagy dokumentáltan elutasított;
- `available` csak `t`,`f`,NULL ismert szabály szerint, ne jelenjen meg „booked” oszlop;
- pozitív, értelmezhető árak; hiányzó, túlzó és pénznemként nem validált quote-ok elkülönítve / dokumentáltan kizárva;
- date dim lefedi a calendar és quote dátumokat; ünnepnap-flag helyes mintadátumokon;
- mindkét fact külső kulcsa érvényes; snapshotonként a várt sorok száma ellenőrizhető;
- újrafuttatás után változatlan adatokkal ugyanaz a rekorddarabszám, nincs duplikáció;
- a `fact_price_quote` sorainak száma nem nő 365-szörösére a calendarral történő összekapcsolás miatt;
- ML leakage-feature-ök tiltása és fix seed használata; baseline tanítás/test megismételhető;
- CI / offline tesztek API-hívás nélkül, mockolt REST válaszokkal, helyi mintákon.

## 9. Reprodukálhatóság és javasolt repószerkezet

Alapértelmezett elrendezés; eltérhetsz tőle, ha jobb, de indokold és dokumentáld:

```text
budapest-airbnb-bi/
├── CODEX_HANDOVER.md
├── README.md
├── pyproject.toml
├── uv.lock                    # ha uv-t használsz
├── .gitignore
├── .env.example
├── docker-compose.yml         # postgres + metabase (perzisztens volume)
├── config/
│   └── settings.example.yaml
├── data/
│   ├── raw/                   # *.csv.gz, gitignore
│   └── cache/                 # Overpass / Nager API válaszok, gitignore
├── sql/
│   ├── 001_schemas.sql
│   ├── 002_tables.sql
│   └── 003_views.sql
├── src/airbnb_bi/
│   ├── __init__.py
│   ├── config.py
│   ├── cli.py
│   ├── db.py
│   ├── etl/
│   │   ├── ingest_listings.py
│   │   ├── ingest_calendar.py
│   │   ├── ingest_osm.py
│   │   ├── ingest_holidays.py
│   │   └── build_dwh.py
│   ├── features/
│   │   └── geospatial.py
│   └── ml/
│       ├── train.py
│       └── evaluate.py
├── tests/
│   ├── fixtures/
│   ├── test_transformations.py
│   ├── test_data_quality.py
│   └── test_ml.py
└── docs/
    ├── architecture.md
    ├── data_dictionary.md
    └── lectures/             # BME előadásdiák (ha a felhasználó másolja ide)
```

**A fájlok lehetnek csak a Codex beszélgetésének csatolt kontextusában**, nem feltétlenül a repóban. A Codexnek ezt ellenőriznie kell. Ne hivatkozz az itt használt `/mnt/data` útvonalra végső projektútként; minden projektút legyen relatív és konfigurálható. Ne commitold a nyers adatállományokat. Ne indíts fizetős felhőszolgáltatást.

## 10. BME-előadásdiák és hivatalos beadandó — KÖTELEZŐ KONTEXTUS

**A felhasználó a teljes kurzus diasorait is beteszi a Codex kontextusába.** Ezeket tekintsd a technikai tervezés elsődleges **oktatási** referenciájának: a rendszer jól legyen megfeleltethető az ott tanult BI-architektúrának, dimenzionális modellezésnek, ETL-nek, Python pipeline-nak, Dockernek és dashboardnak. A tényleges forrásadat-tényeket mindig a CSV-kből ellenőrizd. A diák nem írják elő valamennyi megemlített technológia használatát.

**Elsőként nézendő anyagok:**

1. `Üzleti Intelligencia opcionális nagyházi specifikáció sablon.pdf` (és a feltöltött, felhasználó által módosított `.docx` specifikáció) — kiírás, **2+ adatforrás**, **4–5 ETL-job**, **2–3 dinamikus riport**, tesztek, szakmai értékelés; a kiírás a jelentkezési specifikációra legfeljebb **1 oldalt** ír.
2. `05-python-pipeline.pdf` — Python BI-lánc, pandas/Polars, reprodukálható környezet, orkesztrációs alternatívák, `scikit-learn` és helyes ML-kiértékelés; különösen **3–6., 53–56.** dia/oldal.
3. `modern-adattarolasi-technikak.pdf` — dimenzionális modellezés, csillagséma, granularitás, több ténytáblás galaxis-séma, SCD; különösen **13–22.** oldal.
4. `04-monitoring-nyilt-bi-terkep.pdf` — **Metabase** külön blokk, nyílt BI-eszközök és térképes adatok; különösen **41–47.** oldal; ezért választottuk a Metabase-t a Power BI helyett.
5. `03-microsoft-bi-stack-powerbi-docker.pdf` — **Docker Compose**, konténerek, közös hálózat / volumenek; különösen **16–19.** oldal.
6. `04 Adat betöltés és feldolgozás, ETL.pdf` / `Adat betöltés és feldolgozás, ETL.pdf` — RAW, stage, DWH és ETL-fogalmak.
7. `02 Architekturak BI rendszerek.pdf` — BI-architektúra, forrás és adattárház, riportolás.
8. `GY03 ETL.pdf`, `GY03 ETL Gyakorlat_segedlet.pdf` — jobok, ETL-végrehajtási megfontolások.

**További, kontextusban elérhető előadások:**

- `01 Bevezetes dontestamogatas.pdf`
- `02-bigdata-hadoop.pdf`
- `06-bi-a-felhoben.pdf`
- `04-monitoring-nyilt-bi-terkep.pdf`
- `Adatforrasok es esemenyfeldolgozas_v3.pdf` (a valós fájlnév ékezetes is lehet)
- `GY02 NoSQL.pdf`, `GY02 NoSQL Gyakorlat.pdf`
- `bme-lecture.pdf`

Ezek háttéranyagok: csak célzottan olvasd őket, ha az adott részfeladathoz relevánsak. **Nem kell** Hadoopot, NoSQL-t, felhőt vagy Databrickset bevezetni azért, mert ezek előadáson elhangzottak.

**Megjegyzés a legutóbbi felhasználói `.docx` specifikációról:** több régi elírást / megfogalmazást is tartalmazhat, például `fact_daily_availablity` (helyesen `fact_daily_availability`), `calendar` „napi ár beolvasása” (nincs ilyen mező), és „csillagséma” (itt két közös dimenziós ténytábla van). **Implementációban a javított fogalmakat használd**, a specifikáció frissítését külön jelezd.

## 11. Indítási terv — Codexnek kiadott konkrét fejlesztési sorrend

### Fázis A — Első iteráció: működő alap és valós adatséma (MOST)

- Nézd át a repót és az összes rendelkezésre álló csatolt specifikációt / fontos diaanyagot.
- Készíts `README.md`-t: cél, scope, források, telepítés, ismert adatkockázatok.
- Hozd létre a Python package/konfiguráció alapját (`pyproject.toml`, logger, `.env.example`, `.gitignore`, `pytest`).
- `docker-compose.yml`: PostgreSQL + Metabase, **külön perzisztens volume**, egészségellenőrzések, egyszerű portok. A Metabase alkalmazásadatainak elvesztését előzd meg. Ne állíts be alapértelmezett éles jelszót a repóban.
- Legyen adat-inspekciós CLI, amely a **valós feltöltött** `.csv.gz` fájlokból kimutatja a sor- és oszlopszámot, hiányzó értékeket, kulcsokat, dátumtartományt, ármezők meglétét és a currency-ellentmondást.
- Készíts SQL migrációkat a `raw`, `stage`, `dwh` rétegekhez, legalább a szükséges dimenzió/fact séma alapjával.
- Kis mintán (**pl. 100–500 listing**) valósíts meg egy minimális `ingest_listings` + `ingest_calendar` + `build_dwh` folyamatot, amelyből egy PostgreSQL view olvasható. Ne töltsd be elsőre a teljes 4,1 millió rekordot.
- Írj és futtass unit/integrációs teszteket, naplózd a futtatáshoz szükséges pontos parancsokat.
- **Állj meg ennél az ellenőrizhető állapotnál**, foglald össze a változtatásokat és a nyitott kérdéseket, mielőtt OSM, ünnepnapok vagy ML következne.

**Az első iteráció elfogadási kritériumai:**

- A projektnek van értelmes `README.md`, `.env.example`, reproducible dependency setup és `docker-compose.yml`.
- Egy paranccsal elindítható a DB és a Metabase; a PostgreSQL kapcsolat ellenőrizhető.
- A data-inspection parancs helyesen kimondja, hogy **calendar napi `price` nincs**.
- A kis mintás betöltés után a `fact_daily_availability` kulcsai és darabszámai konzisztensek, a quote-adatok **külön** kerülnek tárolásra.
- Ugyanaz a bemeneti snapshot újrafuttatása nem duplikál rekordot.
- A tesztek futnak és dokumentáltak; a kiírt fájlok nem tartalmaznak nyers adatot vagy titkot a gitben.

### Fázis B — Teljes ETL és DWH

Nagyállományos, chunkos / PostgreSQL `COPY` betöltés; öt job; nézettáblák; minőségellenőrzések; retry/cache; minden data lineage alapadat.

### Fázis C — Külső API-gazdagítás

Overpass két POI-típussal + Nager.Date; helyi cache; újrafuttathatóság és két darab új listing feature.

### Fázis D — Metabase

Három dashboardoldal és valódi szűrés/lefúrás; snapshot és értelmezési korlátok feltüntetése.

### Fázis E — ML és bemutató

Ármodell baseline-nal, elkülönített teszttel, reprodukálható metrikákkal; prediction tábla + vizuál; élődemó-forgatókönyv és tömör dokumentáció.

## 12. A Codex első válaszának elvárt formája

A kódolás előtt **röviden** mutasd be:

1. Mely konkrét csatolt fájlok és előadásdiák érhetők el a környezetedben.
2. Mely részeket implementálod az **első iterációban**, mit hagysz későbbre.
3. Mi a legfontosabb adatszemantikai veszély (nincs napi ár a calendarban).

Ezután **valósítsd is meg** a Fázis A feladatait az elérhető környezetben, ne csak tervet írj. A végén sorold fel a létrehozott fájlokat, futtatott parancsokat, teszteredményeket és a maradék akadályokat. Ne állíts futási sikert, ha nem futtattál tesztet.

---

**Döntési prioritás:** tényleges adatok helyessége → kurzus követelményei és diák → egyszerű, reprodukálható implementáció → vizuális bemutathatóság → opcionális kényelmi funkciók.
