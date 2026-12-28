# Phoenix Heat Forecaster

A data pipeline and forecast of how extreme heat drives electricity demand in Salt River Project's (SRP) Phoenix service area.

Air conditioning pushes Phoenix's electricity demand to its peak every summer, and utilities plan generation around those peaks. This project collects hourly demand and weather data, and will use them to forecast demand up to seven days ahead.

**Status: in progress.** The extractor works, and hourly data since 2019 is stored in AWS S3. dbt cleans it and builds the model inputs, running locally on DuckDB for now. The forecast models are trained and tested on past months. The Athena tables, daily automation and dashboard are not built yet.

## How it fits together

```mermaid
flowchart LR
  EIA[EIA API<br/>SRP demand] --> X[Python extractor]
  OM[Open-Meteo API<br/>Phoenix weather] --> X
  X --> S3[(AWS S3)]
  S3 --> A[Athena + dbt<br/>clean and test]
  A --> M[Forecast model]
  M --> D[Streamlit dashboard]
  classDef planned stroke-dasharray: 5 5
  class A,M,D planned
```

Dashed boxes are not built yet. GitHub Actions will run the whole pipeline daily.

## What the data shows

![Scatter plot of SRP hourly demand against Phoenix temperature. Demand is flat up to about 75°F, then climbs steeply.](docs/demand_vs_temperature.png)

Demand is flat in mild weather, then climbs steeply above about 75°F. At 110°F and above, the typical hour uses about 2.5 times as much electricity as at 60 to 75°F (data from January 2023 to December 2026).

The chart is made in [notebooks/explore.ipynb](notebooks/explore.ipynb).

**COVID did not noticeably distort total demand.** Compared with 2019 at the same temperature, time of day, season and type of day, summer weekday demand was about 2% higher in 2020, less than the increases in 2021 to 2023. The model can therefore use the 2020 data, which includes 133 hours at 110°F or above.

## Progress

| Stage | Tools | Status |
|---|---|---|
| Explore the data | pandas, matplotlib | Done |
| Extract demand and weather | Python, EIA and Open-Meteo APIs | Done, saves locally or to S3 |
| Store and query | AWS S3, Athena | In progress: data is in S3, Athena is waiting on an AWS account access issue |
| Clean and test | dbt, DuckDB | Done locally, moves to Athena later |
| Forecast demand | LightGBM, linear regression | Trained and scored, live predictions are next |
| Run daily | GitHub Actions | Planned |
| Dashboard | Streamlit | Planned |

## How the extractor works

- **Coverage:** every hour from January 2019 onward, the earliest EIA's API goes back.
- **Demand:** hourly SRP demand, and SRP's own day-ahead forecast, from the [U.S. Energy Information Administration](https://www.eia.gov/opendata/) (EIA).
- **Weather:** hourly temperature, "feels like" temperature, humidity and sunlight at Phoenix Sky Harbor, from [Open-Meteo](https://open-meteo.com/).
- **Storage:** Parquet files, one folder per day, with all times in UTC.
- **Safe to re-run:** each run replaces the days it downloads, so nothing is duplicated.
- **Handles failures:** temporary API errors are retried, and nothing is saved unless every download succeeds.
- **Raw data stays raw:** bad readings are kept as they arrived and cleaned later in dbt.

## How the cleaning works

dbt builds a clean table, `int_hourly_demand_weather`, with a row for every hour.

- **Impossible readings are blanked:** anything above 15,000 MWh, or below half the typical level of the hours around it.
- **Gaps stay blank.** No demand values are estimated.
- **Suspect data is labeled:** `is_suspect` marks demand from March 2026 onward (see below).
- **Tests run on every build,** including made-up examples that check each cleaning rule.

## What the model will learn from

A second table, `fct_demand_features`, adds the inputs for two forecasts: the next 24 hours and the next 7 days.

- **Weather:** temperature, "feels like" temperature, humidity, sunlight, and the average and highest temperature over the past 24 hours.
- **Past demand:** the same hour 1, 2, 7 and 14 days earlier. The 7-day forecast only uses the last two, because the others would not be known yet.
- **Calendar:** hour, day of the week, weekends and federal holidays.

## Results so far

The models learned from January 2019 to February 2025 and were scored on March 2025 to February 2026. The table shows the average miss on the 23 days that reached 110°F, in MWh.

| | 7-day forecast | 24-hour forecast |
|---|---|---|
| Copy the same hour last week | 604 | 600 |
| Copy the same hour yesterday | not known in time | 340 |
| **LightGBM, given the weather forecast** | **435** | **300** |
| Linear regression, given the weather forecast | 516 | 330 |
| LightGBM, given the real weather | 356 | 287 |

- **7 days ahead:** 28% less error than copying last week.
- **24 hours ahead:** 12% less error than copying yesterday, and 50% less than copying last week.

The weather forecast rows are the realistic ones, because the real weather is not known in advance. All scores are in [docs/metrics.json](docs/metrics.json).

**How the scores are kept fair:**

- The test months come after every month used for training.
- Each model only sees demand that EIA would have published by then.
- Weather forecasts are corrected by their average miss over the previous 30 days, using only days that had already finished.

**Limits:**

- **The test months have been scored twice.** The first run led to two fixes, for growing demand and mismatched weather sources. Both were chosen using the validation year (March 2024 to February 2025), not the test.
- **The models still predict too low on hot days,** because demand keeps growing.
- **SRP's own day-ahead forecast is more accurate:** its average miss on these days is 230 MWh.
- **One test summer:** the 110°F results rest on 23 days in 2025.
- **No live predictions yet:** the models are only scored on past months.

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

# Clean the data and test the result
(cd dbt && dbt build)

# Download old weather forecasts, then train and score the models
python -m phx_heat.extract.past_forecasts
python -m phx_heat.ml.train
```

On a Mac, LightGBM also needs `brew install libomp`.

Files are saved to `data/raw/`. The notebook reads two CSV files made by an earlier script, so run `python src/extract.py` before opening it.
