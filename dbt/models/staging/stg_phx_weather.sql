-- One row per hour of weather. Where both sources have an hour, the history source wins.
with ranked as (
    select
        *,
        row_number() over (
            partition by ts_utc
            order by case when source_api = 'archive' then 0 else 1 end, ingested_at desc
        ) as choice
    from {{ source('raw', 'raw_openmeteo_hourly') }}
)

select
    ts_utc,
    temperature_2m_f as temp_f,
    apparent_temperature_f as apparent_temp_f,
    relative_humidity_2m_pct as rh_pct,
    shortwave_radiation_wm2 as ghi_wm2,
    source_api as weather_source
from ranked
where choice = 1
