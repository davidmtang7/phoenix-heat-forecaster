# Phoenix Heat Forecaster

A data pipeline and forecast of how extreme heat drives electricity demand in Salt River Project's (SRP) Phoenix service area.

Air conditioning pushes Phoenix's electricity demand to its peak every summer, and utilities plan generation around those peaks. This project collects hourly demand and weather data, and will use them to forecast demand up to seven days ahead.

**Status: in progress.** The extractor works and saves data locally. Cloud storage, the forecast model and the dashboard are not built yet.

## What the data shows

![Scatter plot of SRP hourly demand against Phoenix temperature. Demand is flat up to about 75°F, then climbs steeply.](docs/demand_vs_temperature.png)

Demand is flat in mild weather, then climbs steeply above about 75°F. At 110°F and above, the typical hour uses about 2.5 times as much electricity as at 60 to 75°F (data from January 2023 to December 2026).

The full analysis is in [notebooks/explore.ipynb](notebooks/explore.ipynb).

## Progress

| Stage | Tools | Status |
|---|---|---|
| Explore the data | pandas, matplotlib | Done |
| Extract demand and weather | Python, EIA and Open-Meteo APIs | Done, saves locally |
| Store and query | AWS S3, Athena | Next |
| Transform and test | dbt | Planned |
| Forecast demand | LightGBM | Planned |
| Run daily | GitHub Actions | Planned |
| Dashboard | Streamlit | Planned |

## How the extractor works

- **Demand:** hourly SRP demand, and SRP's own day-ahead forecast, from the [U.S. Energy Information Administration](https://www.eia.gov/opendata/) (EIA).
- **Weather:** hourly temperature, "feels like" temperature, humidity and sunlight at Phoenix Sky Harbor, from [Open-Meteo](https://open-meteo.com/).
- **Storage:** Parquet files, one folder per day, with all times in UTC.
- **Safe to re-run:** each run replaces the days it downloads, so nothing is duplicated.
- **Handles failures:** temporary API errors are retried, and nothing is saved unless every download succeeds.
- **Raw data stays raw:** bad readings are kept as they arrived and will be cleaned in dbt.

## Known data issues

- **SRP demand looks too low from March 2026 onward.** Reported demand falls well below SRP's own forecast, by about 1,500 MWh in a typical hour in December 2026, while demand at neighboring utility APS does not drop. This points to a reporting problem, so the period should not be used to train or test the model as is.
- **A few readings are blank or impossible,** such as 70,313 MWh in one hour, when the real peak is about 9,300 MWh.
- **Temperatures are weather-model estimates,** not thermometer readings, and appear to run low on the hottest days.

## Run it

You need Python 3.12 and a free [EIA API key](https://www.eia.gov/opendata/register.php).

```bash
git clone https://github.com/davidmtang7/phoenix-heat-forecaster.git
cd phoenix-heat-forecaster
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -e .
cp .env.example .env   # then add your EIA key to .env
```

```bash
# Refresh the most recent days
python -m phx_heat.extract.run --local

# Download a date range
python -m phx_heat.extract.run --local --start 2019-01-01 --end 2026-12-22

# Run the tests
pytest
```

Files are saved to `data/raw/`. The notebook reads two CSV files made by an earlier script, so run `python src/extract.py` before opening it.
