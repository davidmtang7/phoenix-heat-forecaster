# Phoenix Heat Forecaster

[![Tests](https://github.com/davidmtang7/phoenix-heat-forecaster/actions/workflows/tests.yml/badge.svg)](https://github.com/davidmtang7/phoenix-heat-forecaster/actions/workflows/tests.yml) [![Daily forecast](https://github.com/davidmtang7/phoenix-heat-forecaster/actions/workflows/daily.yml/badge.svg)](https://github.com/davidmtang7/phoenix-heat-forecaster/actions/workflows/daily.yml)

**[Open the live dashboard](https://phoenix-heat-forecaster.streamlit.app)**

A data pipeline and forecast of how extreme heat drives electricity demand in Salt River Project's (SRP) Phoenix service area.

Air conditioning pushes Phoenix's electricity demand to its peak every summer, and utilities plan generation around those peaks. This project collects hourly demand and weather data every day and uses them to forecast demand up to seven days ahead.

**Status: running daily.** Hourly data since 2019 is stored in AWS S3. dbt cleans it and builds the model inputs, running on DuckDB for now. The forecast models are trained, tested on past months, and can predict the next 7 days. GitHub Actions runs it every morning. A [public dashboard](https://phoenix-heat-forecaster.streamlit.app) shows the results. The Athena tables are not built yet.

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
  class A planned
```

The dashed box is not finished yet. dbt runs on DuckDB until Athena access works.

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
| Forecast demand | LightGBM, linear regression | Done |
| Run daily | GitHub Actions, AWS S3 | Done |
| Dashboard | Streamlit, Altair | Done, [live](https://phoenix-heat-forecaster.streamlit.app) |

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

## What the model learns from

A second table, `fct_demand_features`, holds the inputs for two forecasts: the next 24 hours and the next 7 days. Each model predicts how much demand will change from a starting point: the same hour yesterday for the 24-hour forecast, and the same hour last week for the 7-day one.

- **Weather:** temperature, "feels like" temperature, humidity, sunlight, and the average and highest temperature over the past 24 hours.
- **Temperature change:** how much hotter or cooler it is than at the starting point. This was the most useful input added.
- **Past demand:** the same hour 1, 2, 7 and 14 days earlier. The 7-day forecast only uses the last two, because the others would not be known yet.
- **Calendar:** hour, day of the week, weekends and federal holidays.

## Results

The models learned from January 2019 to February 2025 and were scored on March 2025 to February 2026. The table shows the average miss in MWh. The hot days are the 23 that reached 110°F.

| | All hours | Hot days |
|---|---|---|
| **7 days ahead** | | |
| Copy the same hour last week | 392 | 598 |
| Linear regression | 318 | 461 |
| **LightGBM** | **208** | **252** |
| **24 hours ahead** | | |
| Copy the same hour yesterday | 227 | 340 |
| Linear regression | 210 | 310 |
| **LightGBM** | **148** | **222** |

- **7 days ahead:** 58% less error on hot days than copying last week.
- **24 hours ahead:** 35% less error on hot days than copying yesterday.

Every model here was given the weather forecast from that time, not the real weather, because the real weather is not known in advance. All scores, including the real-weather ones, are in [docs/metrics.json](docs/metrics.json).

**How the scores are kept fair:**

- The test months come after every month used for training.
- Each model only sees demand that EIA would have published by then. Replacing everything after the forecast time with random numbers did not change the predictions.
- Weather forecasts average three weather services, and are corrected by their average miss over the previous 30 days, using only days that had already finished.

**Limits:**

- **The test months have been scored three times,** once for each version of the models. Changes were chosen using earlier years, not the test, but a fresh summer would be stronger proof.
- **One test summer:** the hot-day results rest on 23 days in 2025.
- **The 24-hour model still predicts too low on hot days,** by about 90 MWh on average.

For context, SRP's own day-ahead forecast misses by 162 MWh over all hours and 230 on hot days in the same period. The 24-hour model is close to that, but the two may not be made at the same time of day, so this is not a like-for-like comparison.

## Live predictions

Every morning at about 6 AM Phoenix time, GitHub Actions downloads new data, cleans and tests it, and predicts the next 24 hours and the next 7 days. Every day's predictions are kept in S3. A failed run is tried once more after 20 minutes, and missed days are filled in by the next run. No AWS key is stored ([how GitHub signs in](infra/github/README.md)).

- **They start from SRP's own day-ahead forecasts for past hours,** not from reported demand, which has looked too low since March 2026 (see below).
- **They come from a newer model:** the same recipe as the scored one, but trained through February 2026. The scores above belong to the tested model, not to live predictions.
- **They cannot be scored yet,** because the reported demand to check them against is the data that looks wrong.

To show how the tested model behaves, `replay` predicts the hottest week of the test period, August 2 to 8, 2025, as if it were made just before that week began. The average miss was 260 MWh, against 470 for copying the week before.

The dashboard also shows the last 7 days: the newest saved 7-day forecast whose hours have all been reported, next to SRP's own day-ahead forecast. Reported demand can be turned on, but starts off because it looks too low. The view moves forward with each daily run. It compares two forecasts, so it is not an accuracy score.

## Dashboard

[Live here](https://phoenix-heat-forecaster.streamlit.app). Five pages: the next 7 days, a replay of the last 7 days or of the hottest week of the test period, accuracy scores, how heat drives demand, and the data problems found along the way.

The dashboard does no modeling. After each daily run, [export.py](src/phx_heat/export.py) writes a few small files, and the [app](app/streamlit_app.py) reads them from S3 with a key that [can only read those files](infra/dashboard/read-only-policy.json). Without a key, it reads the local copies.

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

# Download old weather forecasts
python -m phx_heat.extract.past_forecasts

# Compare model ideas on the validation year, without scoring the test
python -m phx_heat.ml.train --validate-only

# Train the final models and score them on the test months
python -m phx_heat.ml.train

# Retrain on every good month, then predict the next 7 days
python -m phx_heat.ml.train --live
python -m phx_heat.ml.predict

# Replay the hottest week of the test period
python -m phx_heat.ml.replay

# Write the dashboard's files, then open it
python -m phx_heat.export
streamlit run app/streamlit_app.py
```

On a Mac, LightGBM also needs `brew install libomp`.

### Or run it with Docker

Docker runs the project without installing Python, its packages or `libomp`. It uses your `data/` folder, which starts empty in a new clone, so follow the steps above once to download data and train the models. Then:

```bash
docker compose up dashboard          # open http://localhost:8501
docker compose run --rm pipeline     # download new data, clean it and predict
```

Files are saved to `data/raw/`. The notebook reads two CSV files made by an earlier script, so run `python src/extract.py` before opening it.
