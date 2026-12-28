-- Fails if the data runs past the last holiday listed in seeds/us_holidays.csv.
select max(ts_local) as newest_hour
from {{ ref('int_hourly_demand_weather') }}
having max(cast(ts_local as date)) > (select max(holiday_date) from {{ ref('us_holidays') }})
