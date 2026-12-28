-- Each place, metric and hour should appear once.
select location_id, metric_name, ts_utc
from {{ ref('int_observations_long') }}
group by location_id, metric_name, ts_utc
having count(*) > 1
