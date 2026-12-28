-- The clean table: one row per hour, with demand and weather side by side.
with joined as (
    select
        d.ts_utc,
        d.ts_utc - interval '7' hour as ts_local,  -- Phoenix is UTC-7 all year
        d.demand_mwh,
        d.reading_status,
        w.temp_f,
        w.apparent_temp_f,
        w.rh_pct,
        w.ghi_wm2,
        w.weather_source
    from {{ ref('stg_srp_demand') }} as d
    left join {{ ref('stg_phx_weather') }} as w on w.ts_utc = d.ts_utc
),

with_daily_max as (
    select
        *,
        max(temp_f) over (partition by cast(ts_local as date)) as daily_max_temp_f
    from joined
)

select
    *,
    temp_f >= 110 as is_110f_plus,
    daily_max_temp_f >= 110 as is_110f_day,
    ts_local >= timestamp '{{ var("suspect_from") }} 00:00:00' as is_suspect
from with_daily_max
