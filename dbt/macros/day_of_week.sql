{# Monday = 1 through Sunday = 7. #}
{% macro day_of_week(column) -%}
  {%- if target.type == 'duckdb' -%} isodow({{ column }})
  {%- else -%} day_of_week({{ column }})
  {%- endif -%}
{%- endmacro %}
