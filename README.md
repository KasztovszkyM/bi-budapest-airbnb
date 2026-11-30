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

A parancs üres adatbázison és az A fázis mintáján is fut. Bővítéskor az eredeti batch, a meglévő kulcsok és a forrásfájlok lenyomatai megmaradnak. Külön indított joboknál a naptár bővítéséig a DWH-építés vár. Azonos bemenettel a teljes parancs megismételhető. A teljes snapshotról mintára visszaváltáshoz külön adatbázis szükséges. Mindkét fájl folyamatos olvasással és PostgreSQL COPY-val tölthető.

### Másik snapshot betöltése

Töltsd le az Inside Airbnb azonos budapesti snapshotból származó `listings.csv.gz` és `calendar.csv.gz` fájlját, majd tedd őket például a `data/raw/YYYY-MM-DD/` könyvtárba. A dátum egyezzen a listings `scrape_id` dátumával.

```powershell
.\.venv\Scripts\airbnb-bi run-all --full --with-external --input-dir data/raw/YYYY-MM-DD --snapshot-date YYYY-MM-DD
```

A jobok külön is indíthatók. A `--with-external` az OSM- és ünnepnapi jobot is futtatja, amelyek saját snapshotkönyvtárukban cache-elik a válaszokat. Meglévő cache esetén a `--offline` ezt használja. A DWH snapshotonként külön ingatlandimenzió-sort és tényrekordokat tárol, így egy korábbi snapshot jellemzői megmaradnak. A naptárban az ugyanazon snapshot listings állományában hiányzó ingatlanok sorai kimaradnak, az elutasítások azonosítónkénti darabszáma a `raw.calendar_rejection` táblában megmarad.

Az Inside Airbnb fájlpárját jelenleg a felhasználó tölti le. A pipeline automatikusan letölti a szükséges OSM- és ünnepnapi válaszokat, ha azok nincsenek cache-ben. Az árajánlat-modell tanítása külön parancs. Új snapshot betöltése önmagában nem tanítja újra a modellt és nem készít új becsléseket.

Az elfogadási próbához az Inside Airbnb 2026-06-28-i budapesti állományát töltöttük be a 2026-09-21-i mellé. A júniusi forrás 11 454 ingatlant és 4 182 536 naptári sort tartalmazott. A naptárban öt ismeretlen ingatlanhoz 1 825 sor tartozott, ezeket a `raw.calendar_rejection` nyilvántartja. A DWH-ba 4 180 711 napi tény és 10 549 elfogadott árajánlat került. Ugyanaz a fájlpár második futtatása után a darabszámok nem változtak. A szeptemberi snapshotban 11 240 ingatlan, 4 102 602 napi tény és 10 080 árajánlat maradt.

A próba mindkét snapshothoz ugyanazt a 2026-11-23-i OSM-cache-t és a 2026–2027-es ünnepnapi válaszokat használta. Az OSM és a két Airbnb-snapshot időpontja eltér. A júniusi snapshot korábbi a szeptemberinél, így a próba egy második, eltérő valódi pillanatfelvétel feldolgozását igazolja.

A helyi gépen a teljes júniusi első betöltés naptári ingesztiója 129 másodpercet, a DWH építése 3 407 másodpercet vett igénybe. Az azonos bemenettel megismételt DWH-építés 27 másodpercig tartott. A két pillanatfelvétel naptári tényértékeit és árajánlatait forrássoronként ellenőriztük. A teljes méretű ellenőrzés a `$env:AIRBNB_TEST_LARGE = "1"` beállítással futtatható.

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

Az offline egységtesztek kis tesztadatokat használnak. A PostgreSQL-integrációs próbák az elkülönített tesztadatbázison futnak. A Metabase-próba a telepített riportok válaszait ellenőrzi.

## Metabase-riportok (D fázis)

A C fázisban feltöltött adatbázison, a projekt gyökerében futtasd:

```powershell
docker compose up -d --wait
.\.venv\Scripts\python -m airbnb_bi.metabase
```

A telepítő kiírja a három helyi dashboard címét. A **Budapest Airbnb – piaci riportok** gyűjteményben a grafikus kérdéskészítőben szerkeszthető kérdések találhatók. Üres Metabase első beállításakor a helyi admin belépési adatai a Gitből kizárt `.env.metabase` fájlba kerülnek. Már beállított példánynál az `MB_ADMIN_EMAIL` és `MB_ADMIN_PASSWORD` változókkal add meg a helyi adminfiókot. A PostgreSQL-kapcsolat külön olvasói szereppel a `reporting` séma nézeteit éri el. Az ismételt telepítés név szerint frissíti a generált kérdéseket és a dashboardok elrendezését. Saját változatot másik gyűjteménybe másolj.

| Riport | Mit mutat és hogyan használható? |
|---|---|
| Piaci áráttekintés | Ingatlanszám, medián és kvartilisek Ft/éj egységben. A kerületi táblázat egy kerületére kattintva az egyedi ingatlanok és jellemzőik listája szűkül. A Metabase egy lekérdezésben 2000 részletsort jelenít meg, ezért nagyobb kerület esetén a szállástípus és a férőhely szűrővel lehet tovább szűkíteni. |
| Naptári elérhetőség | A havi oszlopra kattintva a napi grafikon és a napok jellege szerinti táblázat a kiválasztott hónapra szűkül. A Hónap szűrő törlésével visszatér a teljes időszak. A százalék számlálója az elérhető, nevezője az összes megfigyelt ingatlan–nap. |
| Lokáció és árbecslés | Az ellenőrzött ajánlatok összevetése metró- és turisztikai környezet, valamint kerület szerint. A tesztingatlanok becslései és hibamutatói mellett rácstérkép mutatja az ingatlanok koncentrációját. A koordináták közelítő értékek. |

A forrásban a `neighbourhood` mező mind a 11 240 ingatlannál üres, ezért köztes városrészszintet nem lehet belőle megbízhatóan kialakítani.
A rácstérkép a koordinátákat 0,01 fokos cellákba csoportosítja, és a cellánkénti ingatlanszámot mutatja. A háttércsempékhez internetkapcsolat szükséges. A megjelenített helyek adatvédelmi eltolást tartalmazhatnak.

A telepítéskor elérhető legutolsó snapshot az alapértelmezett. Mindhárom oldal külön szűrhető. A beépített felület nyelve a Metabase felhasználói nyelvi beállításától függ.

```powershell
$env:AIRBNB_TEST_METABASE = "1"
.\.venv\Scripts\python -m pytest -q tests/test_metabase.py
```

Az elfogadási próba a kérdéseket a dashboardhoz tartozó szűrőkkel futtatja. Az ingatlanszámot, az egyedi ingatlanok számát és a kiválasztott hónap napi arányait közvetlen adattárházi lekérdezéssel is összeveti.

Az izolált újratelepítési próbában külön virtuális környezet, Compose-projekt, portok és üres kötetek készültek. Az öt job a 100 ingatlanos mintán a helyi forrás- és API-cache-fájlokkal futott. A mintán a modelltanítás, a három riport telepítése és a Metabase elfogadási tesztje is sikerült. A próba a teljes állomány friss letöltését nem vizsgálta.

A 2026-09-21-i snapshot teljes kínálata 11 240 ingatlan, a 10 080 elfogadott ajánlat mediánja 34 629,84 Ft/éj. A böngészős próbán az I. kerület kiválasztása 418 ingatlanra szűkítette a mutatót. A decemberi oszlopra kattintva a napi kérdés 2026. december 1–31. közötti 31 értéket adott vissza.

## Kapcsolat a tananyaggal

A helyi PDF-specifikáció két megfigyelési szintet határoz meg. A javított táblanév `fact_daily_availability`. A közös dimenziók és két ténytábla a *Modern adattárolási technikák* 13–22. oldalán tárgyalt galaxis-sémát követi. A forrás–előkészítés–adattárház felosztást a BI-architektúra és ETL előadások, a külön végrehajtható jobokat a *Python pipeline* diasor, a köteteket a Docker Compose-ról szóló 16–19. dia alapozza meg. A Metabase a nyílt BI-eszközökről szóló előadás 41–47. oldalához kapcsolódik. A csatolt PDF-ek helye `lecture-materials/`.

## Árbecslés és bemutató

```powershell
.\.venv\Scripts\python -m pip install -c constraints.txt -e ".[test]"
.\.venv\Scripts\python -m airbnb_bi.train --snapshot-date 2026-09-21 --input-dir example-data
.\.venv\Scripts\python -m airbnb_bi.metabase
```

A modell a validált forintajánlatokat használja. A 43-as véletlenmaggal létrehozott, ingatlanonként elkülönített 80/20-as felosztáson összmediánt, kerület és szállástípus szerinti mediánt, valamint abszolút hibára optimalizált gradiensnöveléses modellt értékel. Az OSM-mutatók használatáról a tanítóhalmazból elkülönített validációs rész dönt. A modell az ingatlanjellemzőkből dolgozik, a célár és árból származó változók nem szerepelnek bemenetként. Az ingatlantípushoz a betöltött snapshot hash-ével ellenőrzött eredeti listings fájl szükséges.

A verziózott `artifacts/<snapshot>-<verzió>/` mappa tartalmazza a tanított modelleket és az `evaluation.json` kiértékelést. A modell a tanító részhalmazon illesztett. A DWH és a lokációs dashboard kizárólag az elkülönített tesztingatlanok tényleges és becsült ajánlatait, valamint az átlagos abszolút hibát mutatja. A számok egyetlen snapshot keresztmetszetére vonatkoznak, az OSM-adatok időpontja későbbi. A forint/éj érték ajánlati árat jelent. Az 1 millió Ft feletti vagy egyéb okból kizárt árak a modell értékelésében sem szerepelnek.

Bemutatón indítsd el a Compose-t, nyisd meg a piaci áttekintést, válassz kerületet, majd a naptári riportban kattints egy hónapra. A lokációs oldalon hasonlítsd össze a tesztadatok megfigyelt és becsült átlagát és a MAE-t. Az `evaluation.json` tartalmazza az összes baseline és az OSM-abláció hibáját.

Például a 2026. szeptemberi snapshotban az I. kerületi elfogadott ajánlatok mediánja 39 286 Ft/éj, a VII. kerületé 33 415 Ft/éj. A különbség leíró összehasonlítás, a két kerület ingatlanösszetétele eltérhet.

A 2026-09-21-i snapshot 10 080 elfogadott árajánlatából 8 064 került tanításra és 2 016 tesztre. A teszt MAE az összmediánnál 26 142 Ft/éj, a kerület és szállástípus szerinti mediánnál 25 811 Ft/éj. A gradiensnöveléses modell OSM nélkül 22 414 Ft/éj, OSM-mutatókkal 22 351 Ft/éj hibát ért el. A validáció az OSM-mutatós modellt választotta. A korábbi véletlen erdős kísérlet tesztadatai és az új felosztás részben átfednek, ezért az eredményt ugyanazon adatkészleten végzett feltáró összehasonlításként kell értelmezni.

## Ismételt modellvalidáció és árküszöb

```powershell
$env:OMP_NUM_THREADS = "1"
.\.venv\Scripts\python -m airbnb_bi.validate_model --snapshot-date 2026-09-21 --input-dir example-data
```

Az előre rögzített eljárás ingatlanonként elkülönített, háromszor ismételt ötrészes keresztvalidációt használ, 20261130-as véletlenmaggal. A baseline, az OSM nélküli és az OSM-es modell ugyanazokon a tesztingatlanokon szerepel. Az eredeti, egész adatállományra vonatkozó felosztást alkalmazza mindhárom küszöbre, a küszöb feletti ajánlatokat a tanító- és teszthalmazból is kizárja. A [teljes aggregált eredmény](docs/model_validation.json) tartalmazza a részeredményeket és a szkripthash-t.

| Felső árhatár | Ingatlan | Medián ár | Csoportos medián MAE | Modell MAE OSM nélkül | Modell MAE OSM-mel |
|---|---:|---:|---:|---:|---:|
| 500 000 Ft/éj | 10 006 | 34 433 | 19 974 | 16 364 | 16 338 |
| 1 000 000 Ft/éj | 10 080 | 34 630 | 24 537 | 20 848 | 20 780 |
| Felső határ nélkül | 10 113 | 34 689 | 32 344 | 28 650 | 28 592 |

Az 1 milliós küszöb korábbi, konzervatív felülvizsgálati döntés volt. A táblázat érzékenységvizsgálat, önmagában nem igazolja a határértéket. A 33 magasabb ajánlat árvizsgálat céljából a RAW-ban megmarad. A határ nélküli kísérlet csak az ellenőrzött pénznemű, pozitív ajánlatokat használja.

Az 1 milliós határnál a medián abszolút hiba 7 906 Ft/éj, és a becslések 59,5%-a legfeljebb 10 000 Ft-tal tér el a forrástól. A legdrágább 1% az összes abszolút hiba 26,8%-át adja, a legdrágább 10% közel 60%-át. A hibát a drágább ajánlatok erősen befolyásolják, a többi ársávban is marad hiba.

Az OSM-es modell párosított átlagos hibacsökkenése az 1 milliós küszöbnél 67 Ft/éj. A három ismétlésen át ingatlanonként átlagolt hibakülönbségek bootstrap-intervalluma 27–108 Ft/éj. Ez az adott keresztvalidációs becslések újramintázásának bizonytalanságát mutatja, az újratanítás és új snapshot teljes bizonytalanságát nem. Az 500 ezres küszöbnél az intervallum átfogja a nullát. Az adatállományt korábbi modellkísérletekben is használtuk, ezért ez a validáció nem független külső teszt.

