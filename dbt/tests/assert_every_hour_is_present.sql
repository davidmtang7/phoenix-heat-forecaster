-- Bad hours are blanked, never dropped, so each row must be 1 hour after the last.
select ts_utc, previous_ts
from (
    select ts_utc, lag(ts_utc) over (order by ts_utc) as previous_ts
    from {{ ref('int_hourly_demand_weather') }}
) as hours
where ts_utc <> previous_ts + interval '1' hour
