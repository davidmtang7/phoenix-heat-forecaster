{# The median function has a different name in DuckDB and Athena. #}
{% macro window_median(column) -%}
  {%- if target.type == 'duckdb' -%} median({{ column }})
  {%- else -%} approx_percentile({{ column }}, 0.5)
  {%- endif -%}
{%- endmacro %}
