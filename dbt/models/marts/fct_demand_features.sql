-- One row per hour: the demand to predict (demand_mwh) and the clues for predicting it.
with hourly as (
    select * from {{ ref('int_hourly_demand_weather') }}
),

with_recent_heat as (
    select
        *,
        avg(temp_f) over last_24h as temp_mean_24h,
        max(temp_f) over last_24h as temp_max_24h
    from hourly
    window last_24h as (
        order by ts_utc range between interval '23' hour preceding and current row
    )
)

select
    h.ts_utc,
    h.ts_local,
    h.demand_mwh,

    -- Weather
    h.temp_f,
    h.apparent_temp_f,
    h.rh_pct,
    h.ghi_wm2,
    h.temp_mean_24h,
    h.temp_max_24h,

    -- Past demand. Matched by time, so a blank hour can never shift the others.
    -- The 7-day forecast may only use the 168h and 336h columns.
    lag_24.demand_mwh as lag_24h_mwh,
    lag_48.demand_mwh as lag_48h_mwh,
    lag_168.demand_mwh as lag_168h_mwh,
    lag_336.demand_mwh as lag_336h_mwh,

    -- How hot it was at those same hours, to tell how much the weather has changed
    lag_24.temp_f as lag_24h_temp_f,
    lag_24.temp_mean_24h as lag_24h_temp_mean_24h,
    lag_48.temp_f as lag_48h_temp_f,
    lag_48.temp_mean_24h as lag_48h_temp_mean_24h,
    lag_168.temp_f as lag_168h_temp_f,
    lag_168.temp_mean_24h as lag_168h_temp_mean_24h,
    lag_336.temp_f as lag_336h_temp_f,
    lag_336.temp_mean_24h as lag_336h_temp_mean_24h,

    -- Calendar, in Phoenix time
    extract(hour from h.ts_local) as hour_of_day,
    {{ day_of_week('h.ts_local') }} as day_of_week,
    {{ day_of_week('h.ts_local') }} >= 6 as is_weekend,
    holidays.holiday_date is not null as is_holiday,

    -- Labels for choosing rows, not clues for the model
    h.is_110f_plus,
    h.is_110f_day,
    h.is_suspect
from with_recent_heat as h
left join with_recent_heat as lag_24 on lag_24.ts_utc = h.ts_utc - interval '24' hour
left join with_recent_heat as lag_48 on lag_48.ts_utc = h.ts_utc - interval '48' hour
left join with_recent_heat as lag_168 on lag_168.ts_utc = h.ts_utc - interval '168' hour
left join with_recent_heat as lag_336 on lag_336.ts_utc = h.ts_utc - interval '336' hour
left join {{ ref('us_holidays') }} as holidays on holidays.holiday_date = cast(h.ts_local as date)
-- The first two weeks have no "two weeks ago" to look back to.
where h.ts_utc >= (select min(ts_utc) + interval '336' hour from hourly)
