# Budapest Airbnb Market Intelligence

A projekt a budapesti Inside Airbnb kínálat ajánlati árait és naptári elérhetőségét elemzi. Alapértelmezésben az első 100 ingatlan determinisztikus próbamintájával fut. A B fázistól a `--full` kapcsoló ugyanabban az adatbázisban betölti az adott snapshot teljes kínálatát.

## Indítás PowerShellben

Python 3.12, Docker Desktop Linux-konténerekkel és Docker Compose szükséges. A parancsokat a projekt gyökerében futtasd. A helyi telepítés már rendelkezhet kitöltött `.env` fájllal. Új telepítésnél másold le a `.env.example` fájlt `.env` néven, és állíts be benne saját véletlen `POSTGRES_PASSWORD` értéket az első indítás előtt.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -c constraints.txt -e ".[test]"
docker compose up -d --wait
docker compose ps
docker compose exec -T postgres psql -U airbnb -d airbnb -c "select current_database()"
```

A szolgáltatások csak helyileg érhetők el. Az alapértelmezett PostgreSQL-port 5432, a Metabase-é 3000. Ütközés esetén a portok a `.env` fájlban módosíthatók. A PostgreSQL és a helyi demó Metabase-alkalmazásadatbázisa külön névvel ellátott köteten található. A `docker compose stop` leállítja őket, az adatok megmaradnak.

## Adatellenőrzés és betöltés

Az érintetlen `listings.csv.gz` és `calendar.csv.gz` helye alapértelmezésben `data/raw/`. A csatolt példányok az `example-data/` mappában közvetlenül feldolgozhatók. Mindkét könyvtár forrásadatait kizárjuk a Gitből.

```powershell
.\.venv\Scripts\airbnb-bi inspect --input-dir example-data
.\.venv\Scripts\airbnb-bi run-all --input-dir example-data --snapshot-date 2026-09-21 --limit-listings 100
docker compose exec -T postgres psql -U airbnb -d airbnb -c "select * from dwh.daily_availability order by date_key, district, room_type limit 5"
```

Az `inspect` adatbázis nélkül is fut. JSON-kimenete oszloponként megadja az üres értékek számát, a sor- és kulcsstatisztikát, a naptár időhatárait, az ármezőket és az ellenőrzött forintajánlatok mellett megjelenő dollárjelek számát. A napló a standard hibakimenetre kerül.

A helyi `run-all` egy tranzakcióban hajtja végre az `ingest_listings`, `ingest_calendar`, majd a `build_dwh` lépést. A jobok nevükkel külön is indíthatók. A `migrate` önállóan létrehozza a sémát. A migráció automatikusan is lefut. Az adatbázis zárral sorosítja a futásokat. Hiba esetén az adott tranzakció visszagördül.

### Teljes snapshot és újrafuttatás

```powershell
.\.venv\Scripts\airbnb-bi run-all --full --input-dir example-data --snapshot-date 2026-09-21
```

A parancs üres adatbázison és az A fázis mintáján is fut. Bővítéskor az eredeti batch, a meglévő kulcsok és a forrásfájlok lenyomatai megmaradnak. Külön indított joboknál a naptár bővítéséig a DWH-építés vár. Azonos bemenettel a teljes parancs megismételhető. A teljes snapshotról mintára visszaváltáshoz külön adatbázis szükséges. Mindkét fájl folyamatos olvasással és PostgreSQL COPY-val tölthető. Az adatbázis egyetlen forrás-snapshotot kezel.

A `raw.source_lineage` nézetben a fájlnevekhez visszakereshető a batch, a snapshot, a forrás, a betöltés ideje és a SHA-256. A `sample_limit` teljes betöltésnél NULL. Az ajánlatiár-kizárások okait a `stage.listing.quote_status` mező tárolja. A `dwh.price_overview` az ingatlanszámot, az elfogadott ajánlatok számát és az árkvartiliseket adja. A `dwh.monthly_availability` súlyozott havi arányt képez a megfigyelt ingatlan–napokból.

A `raw.job_run` sikeres futásonként tárolja a futás UUID-ját, a job nevét, a batch kulcsát, a kezdő és befejező időpontot, valamint a feldolgozás darabszámait. A tábla a betöltéssel együtt commitolódik. A sikertelen futások hibája és azonosítója a JSON-naplóban található.

### Külső források beszerzése

A `run-all --full --with-external` a naptár után az `ingest_osm` és `ingest_holidays` jobot is meghívja. Az előbbi Budapest területén metróállomásokat és turisztikai POI-kat kér le, az utóbbi a naptár és az árajánlatok éveire a magyar ünnepnapokat. Mindkettő önállóan is indítható.

### A C fázis dimenziói

```powershell
.\.venv\Scripts\airbnb-bi run-all --full --with-external --input-dir example-data --snapshot-date 2026-09-21
.\.venv\Scripts\airbnb-bi run-all --full --with-external --offline --input-dir example-data --snapshot-date 2026-09-21
```

A két külső job az ellenőrzött forrásválaszokból típusos STAGE-rekordokat készít. A `build_dwh` a már betöltött rekordokból frissíti a dimenziókat. Az `OVERPASS_URL` környezeti változóval másik Overpass-végpont választható. A tényleges végpont és a lekérdezés visszakereshető a `raw.external_source` táblában.

A 2026-09-21-i snapshot próbájához az OSM elsődleges végpontján tanúsítványhiba miatt a `https://maps.mail.ru/osm/tools/overpass/api/interpreter` tükörről érkezett a válasz. Friss letöltéshez ez PowerShellben a `$env:OVERPASS_URL = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"` beállítással választható. Az OSM-adatbázis válaszban közölt időpontja 2026-11-23 22:52 UTC. A szeptemberi ingatlanadatokhoz így novemberi térképállapot kapcsolódik.

A válasz 52 metróállomás-objektumot és 732 turisztikai objektumot tartalmazott. A 11 240 ingatlan mindegyikére kiszámítható volt mindkét mutató. Közülük 10 499 körzetében volt legalább egy metróállomás-objektum, 11 130 körzetében legalább egy turisztikai objektum. A 372 dimenzióbeli dátumból 13 kapott ünnepnapjelölést. A két teljes éves Nager.Date-válasz egyenként 13 sort tartalmazott.

| DWH-mező | Értelmezés |
|---|---|
| `dim_listing.metro_count_1km` | Az ingatlan megadott koordinátájától legfeljebb 1 km-re lévő, Budapesten címkézett metróállomás-objektumok száma. |
| `dim_listing.tourism_count_1km` | Ugyanebben a körben `attraction`, `museum`, `gallery` vagy `viewpoint` címkéjű OSM-objektumok száma. |
| `dim_date.is_hungarian_public_holiday` | Igaz az ellenőrzött év országos, `Public` típusú magyar ünnepnapjain, hamis az év többi dátumán. Feldolgozatlan évnél NULL. |
| `dim_date.holiday_name`, `holiday_source` | Ünnepnapon magyar név, a lefedett év összes dátumán a Nager.Date éves forráscíme. |

A távolság gömbi légvonaltávolság (6371 km földsugár). A pontokhoz a koordinátát, a vonalakhoz és relációkhoz az Overpass által visszaadott középpontot használjuk. Az azonos OSM-típusú és azonos azonosítójú objektumot egyszer számoljuk. Egy fizikai hely több külön OSM-objektumként is szerepelhet. A városhatárnál a Budapesten kívüli objektumok kimaradnak. A 0 ellenőrzött üres körzetet, a NULL hiányzó koordinátát vagy feldolgozatlan OSM-forrást jelöl. Az ünnepnapjelölés az áthelyezett munkanapok meghatározására nem alkalmas. Térképadatok: [© OpenStreetMap közreműködői](https://www.openstreetmap.org/copyright).

A nyers válaszok a `--cache-dir` szerinti mappába (alapértelmezésben `data/cache/<snapshot>/`) kerülnek. A `raw.external_source` tárolja a forráscímet, lekérdezést, fájllenyomatot, cache-időt, regisztrálási időt és a visszakapott rekordszámot. Az OSM-válasz a lekérdezéskori térképállapotot mutatja. Átmeneti hálózati hibánál legfeljebb három próbálkozás történik. A `--offline` kapcsoló kötelezővé teszi az érvényes helyi válaszokat. Hiányzó vagy átírt regisztrált gyorsítótár hibával leállítja a jobot.

## Adatmodell és értelmezés

| Réteg | Tartalom |
|---|---|
| `raw` | A batch tárolja a forrást, a snapshot dátumát, a scrape ID-t, a két tömörített fájl SHA-256 lenyomatát és a betöltési időt. A listing rekord a szükséges forrásmezőket eredeti szövegként őrzi. A naptár szűrése folyamatos olvasással, betöltése PostgreSQL COPY-val történik. |
| `stage` | Típusos SQL-nézetek az ingatlanokról, az árminőségi státuszról és a napi elérhetőségről. A forrás t/f jelölése 1/0 értékre képeződik. Üres vagy hibás elérhetőség a mintában visszagörgeti a betöltést. |
| `dwh` | Közös ingatlan-, dátum- és snapshotdimenziók. A napi tény kulcsa ingatlan × nap × snapshot. Az ajánlat kulcsa ingatlan × snapshot, külön érkezési és távozási dátummal. A természetes dátum a dátumdimenzió kulcsa. |
| `dwh.daily_availability` | Elérhető napok és megfigyelt napok száma, valamint az arány snapshot, nap, kerület és szállástípus szerint. Magasabb szinten az összegezett számlálót oszd az összegezett nevezővel. |

A naptár napi árat nem tartalmaz. Az `available=f` jelenthet házigazdai tiltást is. Az elérhetőség egyetlen snapshot előretekintő állapota, így az előrefoglalási horizont befolyásolhatja az időbeli összevetést. Az ár a listings fájlban szereplő, meghatározott tartózkodásra vonatkozó éjszakánkénti **ajánlat**.

Az ár forrása a `price_quote_price_per_night`. A külön `price` mező dollárjele félrevezető. A pénznem ellenőrzése a quote JSON explicit pénznemét és a tételsorok Ft/HUF feliratát használja, a negatív kedvezménysorokat is beleértve. A hiányzó, hibás és bizonytalan pénznemű ár külön státuszt kap. Az A fázis felülvizsgálati küszöbe **1 000 000 Ft/éj**. Az ezt meghaladó ajánlat a RAW-ban és a STAGE-ben megmarad, a ténytáblából kimarad. A küszöb elemzői döntés, teljes piaci elemzés előtt felülvizsgálandó.

## Ellenőrzött eredmények

A 2026-09-21-i forrás 11 240 egyedi ingatlant (90 oszlop) és 4 102 602 naptári sort (5 oszlop) tartalmaz. A naptár 2026-09-22 és 2027-09-28 közötti. Duplikált ingatlan–nap kulcs és árva ingatlanhivatkozás száma egyaránt nulla. Az elérhetőnek jelölt sorok száma 1 927 829. A 10 113 pozitív éjszakánkénti ajánlatból 33 került a küszöb fölé, 10 080 átment az ellenőrzésen. További 1 127 ingatlannál hiányzott az ajánlati ár.

Az A fázis első 100 ingatlanának két betöltése 36 500 napi tényt és 92 ajánlatot adott. A B fázisban ugyanennek a mintának a teljes snapshottá bővítése után 4 102 602 sor került a napi elérhetőség és 10 080 sor az elfogadott ajánlatok ténytáblájába. Az 1 160 kizárt ajánlat okát a STAGE tárolja.

## Tesztek

```powershell
.\.venv\Scripts\python -m pytest -q
# Egyszer kell létrehozni az elkülönített, üres tesztadatbázist.
docker compose exec -T postgres createdb -U airbnb airbnb_test
$env:AIRBNB_TEST_POSTGRES = "1"
.\.venv\Scripts\python -m pytest -q
```

Az offline egységtesztek apró, mesterséges bemenetet használnak. Az integrációs teszt az elkülönített PostgreSQL-adatbázison ellenőrzi a duplikált kulcs elutasítását, a visszagörgetést, az ajánlatok szűrését, a dátumlefedettséget és a megismételhető betöltést. Az eredmények megtekintéséhez nyisd meg a [helyi Metabase-t](http://localhost:3000). Az első beállítás után a PostgreSQL-adatforrás belső gépneve `postgres`, portja `5432`, az adatbázis és a felhasználó neve `airbnb`. A napi nézet a `dwh` sémában található.

## Kapcsolat a tananyaggal

A helyi PDF-specifikáció két megfigyelési szintet határoz meg. A javított táblanév `fact_daily_availability`. A közös dimenziók és két ténytábla a *Modern adattárolási technikák* 13–22. oldalán tárgyalt galaxis-sémát követi. A forrás–előkészítés–adattárház felosztást a BI-architektúra és ETL előadások, a külön végrehajtható jobokat a *Python pipeline* diasor, a köteteket a Docker Compose-ról szóló 16–19. dia alapozza meg. A Metabase a nyílt BI-eszközökről szóló előadás 41–47. oldalához kapcsolódik. A csatolt PDF-ek helye `lecture-materials/`.

A következő, D fázis a három Metabase-riport, a működő szűrés és a lefúrás elkészítése. Az ajánlatiár-modell külön fázist alkot.

