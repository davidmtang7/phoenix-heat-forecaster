{{ config(materialized='view') }}
-- Every measurement in one shape: what was measured, where, when, and the value.
-- A new dataset, such as water or health, is added with another UNION ALL.
{% set weather_metrics = [('temp_f', 'degF'), ('apparent_temp_f', 'degF'), ('rh_pct', 'pct'), ('ghi_wm2', 'W/m2')] %}

select
    'srp_ba' as location_id,
    'electricity' as metric_domain,
    'demand_mwh' as metric_name,
    ts_utc,
    demand_mwh as value,
    'MWh' as unit,
    'eia' as source
from {{ ref('stg_srp_demand') }}

{% for metric, unit in weather_metrics %}
union all
select
    'phx_sky_harbor', 'weather', '{{ metric }}', ts_utc, {{ metric }}, '{{ unit }}', 'open_meteo'
from {{ ref('stg_phx_weather') }}
{% endfor %}
