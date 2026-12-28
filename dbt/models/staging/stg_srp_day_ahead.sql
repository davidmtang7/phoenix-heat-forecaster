-- SRP's own day-ahead forecast, one row per hour, with impossible values blanked out.
-- Live predictions start from it while reported demand looks wrong (see is_suspect).
with forecast as (
    select
        period_utc as ts_utc,
        value_mwh as reported_mwh
    from {{ source('raw', 'raw_eia_srp_demand') }}
    where respondent = 'SRP' and type = 'DF'
),

with_nearby as (
    select
        *,
        {{ window_median('reported_mwh') }} over (
            order by ts_utc
            range between interval '3' hour preceding and interval '3' hour following
        ) as nearby_mwh
    from forecast
)

select
    ts_utc,
    case
        when reported_mwh between 500 and {{ var('max_real_demand_mwh') }}
            and reported_mwh >= 0.5 * nearby_mwh
        then reported_mwh
    end as srp_forecast_mwh
from with_nearby
