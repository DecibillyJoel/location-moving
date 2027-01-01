# Location Moving

Location Moving is a local command line tool. It fetches public US place data into one SQLite file. It scores each place on rent, crime, cost of living, internet, amenities, walkability, demographics, and well-roundedness. It writes a ranked shortlist as a table or a CSV file.

Supported states: all 50 US states and DC.

## Requirements

- Windows, Linux, or macOS.
- Python 3.11 or later.
- Network access for data downloads.
- Free API keys for some sources. See the key list below.
- An optional agent CLI for the optional agent crime lookup providers. The default setup does not need an agent CLI.

## Quick Start (Venv)

The default setup uses a project-local `.venv`. Run the bootstrap script from the repo root.

Linux or macOS:

```sh
./scripts/bootstrap.sh
. .venv/bin/activate
cp .env.example .env
```

Windows PowerShell:

```powershell
.\scripts\bootstrap.ps1
. .venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

If PowerShell blocks the script, run `powershell -ExecutionPolicy Bypass -File .\scripts\bootstrap.ps1`.

Fill `.env` with your API keys. Then run the commands in the Usage section.

The bootstrap creates `.venv`, installs the pinned dependencies from `requirements.txt`, and installs the package in editable mode. It does not change the pinned dependency versions.

The install adds a `places` command. You can also run the tool with `python -m tool`.

Manual setup without the bootstrap script:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
python -m pip install --no-deps -e .
```

## Windows Notes

- Some Windows systems do not have a `python3` command. Use `python` or `py` on Windows.
- If PowerShell blocks `Activate.ps1`, run `Set-ExecutionPolicy -Scope Process Bypass` in the same window.
- Use the array form for the `command` crime provider. Windows command line quoting rules differ from POSIX shell quoting rules.
- The tool resolves a `.cmd` or `.bat` shim on `PATH` before it starts a `command` or agent provider.
- A `command` template must have a non-empty program name.
- `pyarrow 27.0.0` has no Windows ARM64 wheel. Use x64 Python, WSL, or the container on Windows ARM64.

## Optional: Container

The `Containerfile` is an optional path for Docker or Podman. The default path is the project-local `.venv`. The image installs the pinned dependencies and runs `places` as a non-root user. It stores no keys.

Build and run it from the repo root:

```sh
docker build -t location-moving -f Containerfile .
docker run --rm -v "$PWD/data:/work/data" -v "$PWD/reports:/work/reports" location-moving --help
```

In Windows PowerShell, use `${PWD}` in the mount paths. For example, `-v "${PWD}/data:/work/data"`.

The image sets `PLACES_HOME=/work`. Mount `data/` and `reports/` to keep the cache and reports on the host. Mount a config file at `/work/config.toml`. Pass keys with `--env-file .env` at run time. Do not put keys in the image.

## API Keys

Copy `.env.example` to `.env`. Fill in your own values. The tool reads keys from the process environment and from `.env`. An environment variable overrides the same name in `.env`. Set `PLACES_ENV_FILE` to use a different key file path.

Set `PLACES_HOME` to use a project home other than the current directory. The tool resolves `data/`, `config.toml`, and `.env` from `PLACES_HOME`. It warns when the env file has group or other permission bits set.

Never commit `.env`. The repo ignores it.

| Key | Used by | Required |
| --- | --- | --- |
| `CENSUS_API_KEY` | `fetch` | Yes |
| `FBI_API_KEY` | `fetch`, `refresh-crime` | Yes for `refresh-crime`. `fetch` skips FBI when it is absent. |
| `BEA_API_KEY` | `fetch` | No. `fetch` skips BEA when it is absent. |
| `HUDUSER_API_KEY` | `fetch` | No |
| `FCC_API_USERNAME` | `internet` | No |
| `FCC_API_HASH` | `internet` | No |
| `APIFY_API_KEY` | `rent` | Yes for `rent` |

The tool prints the signup URL when a required key is absent. It skips a source with a warning when an optional key is absent. It never prints a key value.

Signup pages:

- `CENSUS_API_KEY`: https://api.census.gov/data/key_signup.html
- `FBI_API_KEY`: https://api.data.gov/signup/
- `BEA_API_KEY`: https://apps.bea.gov/api/signup/
- `HUDUSER_API_KEY`: https://www.huduser.gov/hudapi/public/register?comingfrom=1
- `FCC_API_USERNAME` and `FCC_API_HASH`: https://broadbandmap.fcc.gov/login
- `APIFY_API_KEY`: https://console.apify.com/settings/integrations

## Data Downloads

The tool downloads source data when you run a fetch command. It keeps generated data in ignored local paths.

- `fetch` writes `data/places.sqlite`. It also writes `data/gazetteer.csv` and `data/list1_2023.xlsx` on first use.
- `access` downloads `data/osm/<state>-latest.osm.pbf` when the file is absent. It shows progress and resumes a stalled transfer with an HTTP Range request.
- `internet` downloads `data/ookla/<date>_performance_fixed_tiles.parquet` when the file is absent.
- `rent` fetches Zillow listings through Apify and writes `data/places.sqlite`.
- `verify-crime` writes lookup results to `data/places.sqlite`.
- `rank` and `show` read only `data/places.sqlite`. They do not download data.

All these paths are local caches under the project home. The repo ignores them. You can remove a cache file to force a new download.

## Usage

Run the steps in this order for a new area.

```sh
places fetch --states GA,PA
places access --states GA,PA
places internet --states GA,PA
places rent --states GA,PA --top 100 --dry-run
places rent --states GA,PA --top 100
places verify-crime --states GA,PA --top 100 --dry-run
places verify-crime --states GA,PA --top 100
places rank --states GA,PA --wage 20 --hours 40 --rent-share 0.30 --out reports/shortlist.csv
```

Other commands:

```sh
places refresh-crime --states GA,PA --year 2024
places show "Pittsburgh city, Pennsylvania"
places rank --help
```

The default rent cap is 30% of gross pay. For $20 per hour at 40 hours per week, the cap is $1,040 per month. Use `--wage`, `--hours`, and `--rent-share` to change it.

The `rank --exclude-zero-rent` option drops rows with a rent score of 0. It keeps rows with a missing rent value.

The `rent` command estimates the maximum Apify cost before it calls the actor. It makes one search for each unique place search name. It uses the same result for places that share a search name. Set `--max-cost` to a dollar amount to stop the run when the estimate is higher. The tool stops before it reads the key or calls the actor.

The tool validates state codes and numeric options. A bad state code or a bad numeric value prints an error and exits with status 2. A missing key, a missing config file, or a database error exits with status 1. The supported states are all 50 US states and DC. When `--states` is omitted, the commands use CT, DE, GA, MD, NJ, NC, PA, RI, SC, TN, and VA. A state list accepts commas and repeated codes.

The tool retries temporary HTTP statuses and transport errors a bounded number of times. It honors `Retry-After` and uses capped jitter between retries. It does not retry a permanent 4xx status. It removes keys and secret query values from error messages. It removes the tool's data-source key variables from child processes. It limits and cleans command output and lookup URLs.

## Configuration

The tool has default weights and scoring thresholds. To change them, copy `config.example.toml` to `config.toml`. The tool loads `config.toml` from the repo root when it exists. You can also pass a path with `--config PATH` to `rank`, `rent`, or `verify-crime`.

The `[weights]` table sets the weight of each metric. Set a weight to 0 to remove that metric. A removed metric does not add to the total score. It also does not count in well-roundedness. This example removes walkability:

```toml
[weights]
walkability = 0
```

The default weights are:

| Metric | Weight |
| --- | --- |
| `well_roundedness` | 0.20 |
| `rent` | 0.20 |
| `crime` | 0.20 |
| `property_crime` | 0.10 |
| `cost_of_living` | 0.20 |
| `commutability` | 0.05 |
| `internet` | 0.0125 |
| `amenities` | 0.0125 |
| `demographics` | 0.0125 |
| `walkability` | 0.0125 |

The `[scoring]` table sets crime ramps, property crime ramps, the rent zero share, and the age and density ramps. The `[amenities]` table sets the count target for each amenity category. See `config.example.toml` for each value and its default.

Well-roundedness is the lowest score among the metrics with a weight above zero. A missing metric counts as 0. The tool marks a row as `partial` when an active metric has no data.

The ranked output keeps the FBI baseline rates in `violent_rate` and `property_rate`. It writes the web lookup rates to `crime_web_rate` and `property_crime_web_rate`. The score uses the web rate when it exists. It uses the FBI rate when the web rate is missing.

## Crime Lookup Providers

`verify-crime` uses a pluggable provider. The default provider is `file`. It does not need an agent CLI or a web tool.

Set the provider in the `[crime_web]` section of your config file. You can also override it on the command line with `--provider`, `--lookup-file`, `--command`, `--pi`, and `--timeout`.

| Provider | Behavior |
| --- | --- |
| `file` | Read crime rates from a local JSON or CSV file. This is the default. |
| `command` | Run your command template. The command must print one JSON object. |
| agent mode | Run the matching agent CLI: `pi`, `claude`, `codex`, `gemini`, `opencode`, `cursor`, `copilot`, `aider`, `goose`, `amp`, `kimi`, `qwen`, or `crush`. These adapters are optional. |
| `none` | Disable crime lookup. `verify-crime` prints a message and exits with status 0. |

The default file path is `data/crime_lookup.json`. When the file is absent, `verify-crime` prints a message and exits with status 0. The repo ignores this path.

The file provider accepts a JSON list, a JSON object with a `records` list, a JSON object keyed by geoid, or a CSV file. Each record uses the same field names as the result JSON. These fields are optional:

- `geoid`, `year`, `name`, and `state` select the place.
- `violent_crimes`, `violent_population`, `violent_rate_per_100k`, `violent_scope`, `violent_source_name`, and `violent_source_url`.
- `property_crimes`, `property_population`, `property_rate_per_100k`, `property_scope`, `property_source_name`, and `property_source_url`.
- `notes`.

The tool computes a rate from the count and population when both are positive. It accepts `rate_per_100k`, `population`, `scope`, `source_name`, and `source_url` as aliases for the violent fields.

Example JSON record:

```json
[
  {
    "geoid": "4219576",
    "year": "2024",
    "violent_crimes": 8,
    "violent_population": 8000,
    "property_rate_per_100k": 500.0,
    "violent_scope": "city",
    "violent_source_name": "Local police annual report",
    "violent_source_url": "https://example.gov/report.pdf"
  }
]
```

A command provider template uses these placeholders: `{geoid}`, `{name}`, `{state}`, `{year}`, `{fbi_violent}`, `{fbi_property}`, and `{prompt}`. The tool does not run the command through a shell. On Windows, use the array form.

```toml
[crime_web]
provider = "command"
command = ["python", "scripts/crime_lookup.py", "{geoid}", "{name}", "{state}", "{year}"]
timeout = 180
```

For an agent mode, set `provider` to the mode name. Set `<mode>_path` if the binary is not on `PATH`. For example, set `pi_path` for `pi` and `claude_path` for `claude`.

An agent mode does not whitelist or configure tools. The instructions tell the model to use web access tools only. They also tell the model to return `{"error": "no web access tool available"}` when no web access tool is available. The tool stores that result with status `error` and the error text in `notes`.

The `command` and agent child processes keep your other environment variables. They do not receive the tool's data-source key variables: `CENSUS_API_KEY`, `BEA_API_KEY`, `FBI_API_KEY`, `HUDUSER_API_KEY`, `FCC_API_USERNAME`, `FCC_API_HASH`, and `APIFY_API_KEY`.

## Scoring

Each metric gives a score from 0 to 100. A higher score is better. The total score is the weighted sum of the active metrics.

- Rent: 100 at or below the rent cap. It falls to 0 at the rent zero share of monthly wage.
- Violent crime: 100 at or below the plateau rate. It falls to 0 at the ceiling rate.
- Property crime: 100 at or below the plateau rate. It falls to 0 at the ceiling rate.
- Cost of living: 100 at a BEA index of 80 or less. It falls to 0 at 200 or more.
- Commutability: a weighted mean of grocery, pharmacy, essentials, transit walk time, and transit frequency.
- Internet: a weighted mean of wired share, fast share, latency, and test count.
- Amenities: the mean of twelve category counts against their target counts.
- Demographics: the mean of the age score and population density score.
- Walkability: the EPA National Walkability Index from 1 to 20.
- Well-roundedness: the lowest score among the active metrics.

See `docs/design.md` for the full formula of each metric.

## Data Sources

| Source | Command | Key | Download |
| --- | --- | --- | --- |
| Census ACS place data | `fetch` | `CENSUS_API_KEY` | Census API |
| Census Gazetteer centroids | `fetch` | None | On first `fetch` |
| Census CBSA delineation | `fetch` | None | On first `fetch` |
| FBI Crime Data Explorer | `fetch`, `refresh-crime` | `FBI_API_KEY` | FBI API |
| BEA Regional Price Parities | `fetch` | `BEA_API_KEY` | BEA API |
| HUD Fair Market Rents | `fetch` | `HUDUSER_API_KEY` | HUD API |
| EPA Walkability Index | `fetch` | None | EPA ArcGIS API |
| Census Geocoder | `fetch` | None | Census API |
| OpenStreetMap extracts | `access` | None | Geofabrik on demand |
| FCC Broadband Data Collection | `internet` | `FCC_API_USERNAME`, `FCC_API_HASH` | FCC API |
| Ookla Open Data tiles | `internet` | None | Ookla S3 on demand |
| Zillow asking rents | `rent` | `APIFY_API_KEY` | Apify actor |
| Crime web lookup | `verify-crime` | Provider config | Local file, command, or optional agent CLI |

## Tests

Run the unit tests from the repo root.

```sh
python -m unittest discover -s tests
```

The tests use fake HTTP functions and temporary files. They do not call live APIs or need API keys. The GitHub Actions workflow runs the tests on Linux and Windows.

## License

MIT. See `LICENSE`.
