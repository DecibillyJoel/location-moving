# Relocation Screener Design

## Intent

The tool ranks US places for relocation criteria. It targets low rent, high walkability, and low crime. Every rank must show the numbers and their sources.

Supported states: all 50 US states and DC. The default state list is CT, DE, GA, MD, NJ, NC, PA, RI, SC, TN, VA.

## Goals

- Fetch free public sources and cache them in one SQLite file.
- Filter by a rent cap and a population floor.
- Score and rank the rest on walkability, amenities, commutability, cost of living, internet, violent crime, property crime, rent, demographics, and well-roundedness.
- Show the raw value, source, and data year for one place.

## Non-goals

- No web UI, server, or map.
- No listing search.
- No schools, climate, or taxes.
- No neighborhood detail. One row is one Census place.

## Constraints

- Python 3.11 or later. The standard library, `requests`, `osmium` (pyosmium), and `pyarrow`.
- Keys come from the process environment or the project `.env` file as `CENSUS_API_KEY`, `BEA_API_KEY`, `FBI_API_KEY`, `HUDUSER_API_KEY`, `FCC_API_USERNAME`, `FCC_API_HASH`, and `APIFY_API_KEY`.
- The tool reads keys from the environment. It never prints them.
- A test must not call a live API. Tests pass a fake HTTP function.
- The tool caches each source in SQLite with a fetch date.

## Design decisions

The default wage is $20 per hour at 40 hours per week. The default rent cap is 30% of gross pay.

- No commute anchor.
- Amenities and commutability come from OpenStreetMap extracts plus EPA transit fields. Commutability carries more weight than walkability.
- Rent and cost of living are separate metrics.
- Rent uses the Zillow 1-bedroom asking rent when it is present. Otherwise it uses the HUD 1-bedroom county Fair Market Rent. ACS median gross rent stays as a reference column.
- Cost of Living uses the BEA price level of Goods, Utilities, and Services: Other. It leaves out Services: Rents.
- Internet comes from FCC place broadband summaries and Ookla measured speed tiles. It is one metric with a weight of 0.0125.
- Weights: well-roundedness 0.20, rent 0.20, crime 0.20, property crime 0.10, cost of living 0.20, commutability 0.05, internet 0.0125, amenities 0.0125, demographics 0.0125, walkability 0.0125.
- Well-roundedness is the lowest score among the metrics with a weight above zero. A missing metric counts as 0.

## Approaches

- Chosen: a local Python pipeline into SQLite with a small CLI.
- Rejected: live API calls on every run. It is slower and hits rate limits.
- Rejected: run `mapstack-us`. It is city level only, has 0 stars, and cannot add our weights or rent cap.

## Data sources (checked live 2026-12-27)

1. Census ACS 5-year 2024 at `api.census.gov`. Request: `https://api.census.gov/data/2024/acs/acs5?get=NAME,B01003_001E,B25064_001E,B19013_001E,B01002_001E&for=place:*&in=state:{fips}&key=...`. Needs `CENSUS_API_KEY`. Gives one row per place with population, median gross rent, median household income, and median age.
2. Census Gazetteer 2024 place file. Keyless ZIP. Gives place centroid latitude and longitude by GEOID, and land area in square miles (`ALAND_SQMI`). Population density is population divided by land area.
3. EPA National Walkability Index. Keyless ArcGIS attribute query per state. Request: `where=STATEFP='{fips}'&outFields=GEOID20,NatWalkInd,D4A,D4C&returnGeometry=false&f=json`, paged with `resultOffset` and `resultRecordCount=1000`. Gives `NatWalkInd` from 1 to 20 for each block group. `D4A` is the distance in meters to the nearest transit stop. `D4C` is the weekday 7 to 9 am transit frequency near the block group. EPA marks missing values with a negative sentinel. The tool stores those as `NULL`.
4. FBI Crime Data Explorer. Needs `FBI_API_KEY`. `agency/byStateAbbr/{ST}` gives agency names, types, and coordinates. `summarized/agency/{ori}/V?from=01-{year}&to=12-{year}&type=counts` gives monthly violent crime counts and agency population. `summarized/agency/{ori}/P?from=01-{year}&to=12-{year}&type=counts` gives monthly property crime counts with the same structure. A crime rate is the 12-month sum divided by population, times 100,000. The tool also reads `months_reported`, the count of numeric monthly values, and `participated_population`, the maximum value in `populations.participated_population[agency_name]`. The `crime` table stores the violent fields and the property fields.
5. BEA Regional Price Parities. Needs `BEA_API_KEY`. Dataset `Regional`, year `2024`.
   - Table `MARPP`, geo FIPS `MSA`, lines 2, 4, 5. Gives the price level for each metro area.
   - Table `PARPP`, geo FIPS `{state_fips}999`, lines 2, 4, 5. Gives the price level for the nonmetropolitan part of each state.
   - Table `SARPP`, geo FIPS `STATE`, lines 2, 4, 5. Gives the price level for each state. The tool also reads `SARPP` line 1 as a state all-items reference value.
   - Lines: 2 is Goods, 4 is Services: Utilities, 5 is Services: Other. The Cost of Living index is the mean of the three.
6. HUD Fair Market Rent. Needs `HUDUSER_API_KEY` in the `Authorization: Bearer` header. Request: `https://www.huduser.gov/hudapi/public/fmr/statedata/{STATE}`. Gives one record per county with county FIPS, 1-bedroom and 2-bedroom FMR, and year (`2027` for the live check).
7. Census CBSA delineation file `list1_2023.xlsx`. Keyless. Gives the county FIPS to CBSA code map and the area type. The tool caches the file at `data/list1_2023.xlsx` and parses it with the standard library.
8. Census Geocoder coordinate lookup, keyless. Request: `geocoder/geographies/coordinates` with `x`, `y`, `benchmark=Public_AR_Current`, `vintage=Census2010_Current`, `format=json`. Gives the county name and the 2010 Census block. The first 12 digits of the block GEOID are the 2010 block group for the walkability lookup. The EPA walkability `GEOID20` value is the 2010 block group code.
9. OpenStreetMap state extract from Geofabrik. Keyless file: `https://download.geofabrik.de/north-america/us/{slug}-latest.osm.pbf`. The tool downloads the file to `data/osm/`, shows progress, and resumes a stalled transfer with an HTTP Range request. It parses the file with pyosmium. It gives points of interest, walkable roads, and transit stops. The walk rules are 4.8 km/h, 1600 m reach, and a 150 m snap from the place centroid to a road node.
10. FCC Broadband Data Collection fixed broadband summary by place. Needs `FCC_API_USERNAME` and `FCC_API_HASH` in the request headers. Requests: `https://broadbandmap.fcc.gov/api/public/map/listAsOfDates`, `/downloads/listAvailabilityData/{as_of_date}`, and `/downloads/downloadFile/availability/{file_id}/1`. The tool takes the newest `availability` as-of date (`2026-06-30` at the live check). One ZIP file per state holds the CSV. The tool reads rows where `area_data_type` is `Total`, `geography_type` is `Census Place`, and `technology` is `Cable/Fiber`. When one place has more than one `biz_res` row, it takes `R` first, then `X`, then `B`. `wired_share` is `speed_02_02`. `fast_share` is `speed_100_20`. Both are advertised shares of units, not measured speed.
11. Ookla Open Data measured fixed broadband tiles. Keyless file: `https://ookla-open-data.s3.amazonaws.com/parquet/performance/type=fixed/year={year}/quarter={quarter}/{date}_performance_fixed_tiles.parquet`. The tool caches the file at `data/ookla/` and reads it with pyarrow. A tile is zoom 16, about 610 m at the equator. The columns are `quadkey`, `avg_d_kbps`, `avg_u_kbps`, `avg_lat_ms`, and `tests`.
12. Zillow 1-bedroom rentals through the Apify actor `igolaizola/zillow-scraper-ppe`. Needs `APIFY_API_KEY` in the `Authorization: Bearer` header. Request: `POST https://api.apify.com/v2/acts/igolaizola~zillow-scraper-ppe/run-sync-get-dataset-items?timeout=180` with a JSON input. The input sets `operation` rent, `sortBy` `bedrooms`, `minBeds` 1, `maxBeds` 1, `minBaths` 1, `space` `entirePlace`, `minPrice` 500, `apartmentCommunity` false, `locations` one `"<Place>, <ST>"` string, `locationType` `city`, `maxItems` 8, and `flattenOutput` true. Each result costs $0.0009 on the Apify FREE tier. The tool keeps items where `_type` is `property`, `bedrooms` is 1, and `price.value` is a number. It drops building cards (`_type` `propertyGroup`) on the client. It sorts the kept prices low to high and takes the 2 lowest. The Zillow rent value is the mean of those prices. `rent_1br`, `low_1br`, `high_1br`, `listings_1br`, `url`, and `fetched_at` are stored in the `zillow_rent` table. The cost estimate is about $0.72 for 100 places.
13. Crime rate lookup through a pluggable provider. The `verify-crime` command selects a provider from the config file or the command line. The default provider reads a local JSON or CSV file. The command provider runs a user command template. The optional agent provider runs one CLI harness from a fixed list: `pi`, `claude`, `codex`, `gemini`, `opencode`, `cursor`, `copilot`, `aider`, `goose`, `amp`, `kimi`, `qwen`, or `crush`. Each harness runs in its non-interactive mode with the prompt and system instructions. The harness gets no tool whitelist and no tool-specific configuration. The instructions tell the model to use web access tools only and to return `{"error": "no web access tool available"}` when no web access tool is available. The provider returns one JSON object with `violent_crimes`, `violent_population`, `violent_rate_per_100k`, `violent_scope`, `violent_source_name`, `violent_source_url`, `property_crimes`, `property_population`, `property_rate_per_100k`, `property_scope`, `property_source_name`, `property_source_url`, and `notes`. The tool recomputes each rate from its count and population when both are positive. It rejects the whole result when either rate is below 0 or above 10,000 per 100,000. It keeps a URL only when it starts with `http://` or `https://`. It stores an error object with status `error` and the error text in `notes`. The `crime_web` table stores both results, the source and scope for each kind, the status, and the fetch date.

## Matching rules

- Agency to place, in order. Each step also requires the agency county to equal the place county when both are known.
  1. City-type agency (City, Town, Borough, Township, Village) whose name matches the place name. The agency city name comes from the agency name cut at the first police, bureau, sheriff, or department word. Pick the nearest match by coordinates. Scope is `city`.
  2. County agency (type County) for the place's county from the Census Geocoder lookup. Scope is `county`.
  3. State Police agency (type State Police) for the place's county. Scope is `state_police`. This covers Pennsylvania municipalities without a local police department.
  4. No agency. Scope is `none`.
- No nearest-city fallback. A nearby city's rate is not this place's rate.
- Internet tile match: the tool takes each zoom-16 tile whose center is within 2 km of the place centroid. It weights each tile value by the tile `tests` count. A place with no tile in 2 km has no Ookla value.
- Zillow search name: take the part of the place name before the comma. Drop a trailing legal suffix (`city`, `town`, `borough`, `township`, `village`, `municipality`, `CDP`). Add the state code. Example: `Dormont borough, Pennsylvania` becomes `Dormont, PA`.
- Rent value order: Zillow 1-bedroom rent when present, then HUD 1-bedroom county Fair Market Rent. The `rent_source` column records `zillow` or `fmr`.
- Crime rate order: web lookup rate when present, then the FBI CDE rate. The `crime_source` and `property_crime_source` columns record `web` or `fbi`. The `crime_web` row must be no older than 30 days unless `verify-crime --refresh` is set.
- Crime flags: `partial_months` when `months_reported` is below 12. `partial_population` when `participated_population` is below `agency_population`. `disagree` when the web rate and the FBI rate differ by a factor of 2 or more in either direction. The `crime_flag` column joins flags with `+`. It is `ok` when no flag applies and a crime rate exists. The `property_crime_flag` column applies the same rules to `property_months_reported`, `property_participated_population`, `property_web_rate`, and `property_rate`.

## Scoring

Each metric gives a score from 0 to 100. Higher is better.

- Walkability: `(NatWalkInd - 1) / 19 * 100`.
- Amenities: the equal-weight mean of twelve category sub-scores. The categories are coffee, food_drink, shops, fitness, parks, entertainment, nightlife, social, music, gaming, tech, and nerd. A sub-score is `min(1, count / target) * 100`. The targets are 5, 10, 8, 2, 2, 2, 3, 2, 1, 1, 1, and 1. A count is the number of points of interest inside the 1600 m walk reach. Bar, pub, and nightclub count in nightlife only. Community, conference, event, social, and exhibition centres count in social. Leisure `community_centre` also counts in social. Music shops, musical instrument shops, music schools, and music venues count in music. Video game shops, game shops, amusement arcades, and escape games count in gaming. Electronics shops, computer shops, electronics repair, coworking offices, and coworking spaces count in tech. Book, comic, anime, hobby, model, and art shops and public bookcases count in nerd.
- Commutability: a weighted mean of five parts. The parts are grocery walk time (30), pharmacy walk time (15), essential service types (20), transit stop walk time (15), and EPA transit frequency (20). A walk time scores 100 at 5 minutes and 0 at 20 minutes for errands. It scores 100 at 3 minutes and 0 at 15 minutes for transit. Essentials score 100 at 5 types. Transit frequency scores 100 at 20 trips per hour. A missing transit frequency drops that part. A walk search with no match inside the reach gives 0 for that part.
- Violent crime: 100 at a rate of 150 per 100,000 or less. It ramps linearly to 0 at 325 per 100,000, and stays 0 above 325. The rate is `crime_web_rate` when present, else the FBI CDE `violent_rate`. A missing rate gives no crime score. A web rate without an FBI rate keeps the place unmarked for `partial`. The ranked output keeps the FBI `violent_rate` baseline and puts the web rate in `crime_web_rate`.
- Property crime: 100 at a rate of 750 per 100,000 or less. It ramps linearly to 0 at 1650 per 100,000, and stays 0 above 1650. The rate is `property_web_rate` when present, else the FBI CDE `property_rate`. A missing rate gives no property crime score. The ranked output keeps the FBI `property_rate` baseline and puts the web rate in `property_crime_web_rate`.
- Rent: `clamp(100 * (rent_zero - rent) / (rent_zero - rent_cap))`. Rent at or below the 30% rent cap gives 100. Rent at 50% of monthly wage gives 0. The value is the Zillow 1-bedroom rent when present, else the HUD 1-bedroom county FMR.
- Cost of living: the BEA index is the mean of Goods, Utilities, and Services: Other. The score is `clamp(100 * (200 - index) / 120)`. An index of 80 or less gives 100, 100 gives 83.3, and 200 or more gives 0.
- Cost of living resolution order. The tool takes the first level with a full index:
  1. Metro. The county joins the CBSA code through `county_cbsa`. The area type must be Metropolitan Statistical Area.
  2. Nonmetropolitan portion of the state (`{state_fips}999`).
  3. State (`SARPP`).
- Internet: a weighted mean of four parts. The part weights are wired share 30, fast share 30, latency 25, and test volume 15. A missing part drops out and the other part weights are divided by their sum. Every part is missing gives no value.
  - Wired share: `100 * wired_share`.
  - Fast share: `100 * fast_share`.
  - Latency: `clamp(100 * (80 - ms) / 60)`. 20 ms or less gives 100. 80 ms or more gives 0.
  - Test volume: `clamp(100 * log10(1 + tests) / log10(1001))`. 1000 tests gives 100.
- Demographics: the equal-weight mean of the present age and population density parts. Each part ramps linearly between its limits.
  - Age: `clamp(100 * (age - 25) / 8)` below 33, 100 from 33 to 40, and `clamp(100 * (50 - age) / 10)` above 40. An age of 25 or less, or 50 or more, gives 0.
  - Density: people per square mile of land, `population / land_area_sqmi`. `clamp(100 * (density - 3000) / 3000)` below 6000, 100 from 6000 to 15000, and `clamp(100 * (22000 - density) / 7000)` above 15000. A density of 3000 or less, or 22000 or more, gives 0. A missing or zero land area gives no density part.
- Well-roundedness: the lowest score among the metrics with a weight above zero. A missing metric counts as 0.
- Total: weighted sum. Defaults are well-roundedness 0.20, rent 0.20, crime 0.20, property crime 0.10, cost of living 0.20, commutability 0.05, internet 0.0125, amenities 0.0125, demographics 0.0125, walkability 0.0125.
- The `rank --exclude-zero-rent` option drops rows with a rent score of 0. It does not drop rows with a missing rent value.
- A place with a missing metric stays in the ranking. A missing metric counts as 0 in the total and in well-roundedness. A place with no metric value at all is dropped. The row is marked `partial` when a weighted metric is missing. This covers a place with no crime agency, no rents, or no road within 150 m of the centroid.
- A `crime_scope` of `county` marks a county-level crime rate. A `crime_scope` of `none` marks no crime data.

## Limits

- A place centroid is one point. Large or odd-shaped places get one walkability value.
- A small-town crime rate is noisy. Use `--min-pop` to apply a population floor. The default is 0.
- The property crime score is 100 at or below 750 per 100,000 and 0 at 1,650 per 100,000. The US average property crime rate is about 1,900 per 100,000, so many places score 0.
- The `crime` table has one `year` column for both kinds. If one kind refreshes and the other fails, the old rate is labelled with the new year.
- A county crime rate covers the sheriff's jurisdiction. It is not the town's own rate.
- A state police rate covers the troop's patrol area in the county. It is not the town's own rate.
- The EPA index uses 2019 block groups, which follow 2010 Census block group codes. The tool joins on the 2010 block group from the Census Geocoder.
- HUD Fair Market Rent is one value for the whole county. Two places in the same county get the same rent value.
- Zillow values are asking rents, not total cost. Some listings exclude utilities, parking, deposits, and fees.
- The Zillow sample is up to 8 results per place. Building cards use some of the slots. A place can have 0, 1, or 2 priced 1-bedroom listings.
- The 2 cheapest listings show the low end of the market. They do not show the median rent.
- Only the top `--top` ranked places get Zillow data. The default is 100 places. A place outside the list uses the HUD Fair Market Rent.
- The Zillow search uses the city name. Two places with the same short name in one state share one search.
- The Zillow cache has a default max age of 7 days. `rent --refresh` gets the place again.
- Zillow Terms of Use §5 bans automated collection. The tool calls an Apify-hosted actor.
- BEA metro price levels cover metro areas only. A nonmetropolitan place gets the state nonmetropolitan portion, or the state value when the portion is missing.
- The BEA index leaves out rents and taxes. The tool adds no tax rate.
- The BEA index is a mean of three components. It does not measure price change over time.
- A place that spans several counties uses the first county from the Census Geocoder.
- OpenStreetMap coverage varies. A small town can have fewer mapped shops than real shops.
- A place with no road node within 150 m of its centroid gets no amenities and no commutability value.
- The tool reads one state extract at a time. A place near a state border loses roads and points of interest in the neighbor state.
- EPA `D4A` is shown only. EPA `D4C` is a 2019 block-group value for weekday morning service.
- FCC shares are advertised availability. They do not measure delivered speed or outages.
- FCC data has no provider count at place level. The tool does not score redundancy.
- A place with no FCC row uses the Ookla parts only. A place with no Ookla tile in 2 km uses the FCC parts only.
- Ookla tiles are zoom 16 and about 610 m wide. A tile can overlap a place edge and a nearby larger place.
- Ookla tile values come from speed tests on any fixed connection. A few tests can skew a small place.
- Ookla licenses the open data as CC BY-NC-SA 4.0.
- The web crime lookup trusts the model to find the right document. The URL is stored for review. A wrong jurisdiction or year can pass.
- No automatic check reads the source PDF. The rate is a claim with a citation.
- A web search can return a county rate or a state police rate for a city. The `scope` field records this.
- The web lookup covers the top 100 ranked places only. Other places use the FBI CDE rate.
- The optional agent providers need the selected CLI, a configured model, and a web access tool available to that CLI. They write no session file when the CLI supports that option. The model provider and web access provider receive the prompt and the place name.
- The agent instructions tell the model to treat all page content as untrusted data. They also tell the model to use web access tools only and not to edit files or run shell commands. The CLI keeps its own tool policy.
- A `crime_web` row with status `no_data` is skipped for the max age, like a row with status `ok`.

## Open items for the builder

- Confirm the BEA `SARPP` line code and table name against the live API on first fetch.
- Pick the latest year that has crime data for most agencies. Default to 2024.
