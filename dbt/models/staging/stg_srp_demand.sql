-- One row per hour of SRP demand, with impossible readings blanked out.
with reported as (
    select
        period_utc as ts_utc,
        value_mwh as reported_mwh
    from {{ source('raw', 'raw_eia_srp_demand') }}
    where respondent = 'SRP' and type = 'D'
),

-- The newest hours are blank only because EIA hasn't published them yet.
published as (
    select *
    from reported
    where ts_utc <= (select max(ts_utc) from reported where reported_mwh is not null)
),

-- The typical level around each hour: 3 hours before to 3 hours after.
with_nearby as (
    select
        *,
        {{ window_median('reported_mwh') }} over (
            order by ts_utc
            range between interval '3' hour preceding and interval '3' hour following
        ) as nearby_mwh
    from published
),

checked as (
    select
        *,
        case
            when reported_mwh is null then 'missing'
            when reported_mwh > {{ var('max_real_demand_mwh') }} then 'spike'
            when reported_mwh < 0.5 * nearby_mwh then 'drop'
            else 'ok'
        end as reading_status
    from with_nearby
)

select
    ts_utc,
    case when reading_status = 'ok' then reported_mwh end as demand_mwh,
    reported_mwh,
    reading_status
from checked
