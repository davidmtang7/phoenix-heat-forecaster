"""Chart helpers, so every page looks the same."""
import altair as alt
import pandas as pd

MODEL, REAL, GUESS, SRP = "#257de0", "#f47230", "#9c9c9c", "#0b7a5c"
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"


def finish(chart: alt.Chart) -> alt.Chart:
    return (
        chart.configure(background="#ffffff", font="system-ui, -apple-system, sans-serif")
        .configure_view(stroke=None)
        .configure_axis(gridColor=GRID, domainColor="#c2c2c2", tickColor="#c2c2c2",
                        labelColor=MUTED, titleColor=MUTED, labelFontSize=12, titleFontSize=12,
                        titleFontWeight="normal")
        .configure_legend(labelColor=MUTED, labelFontSize=13, orient="top", title=None,
                          symbolStrokeWidth=3)
        .configure_title(color=INK, fontSize=14, anchor="start", fontWeight=600)
    )


def lines(df: pd.DataFrame, x: str, series: dict[str, tuple[str, str]], y_title: str,
          x_axis: alt.Axis, tooltip_format: str, height: int = 320,
          extra: list[alt.Chart] | None = None, legend: bool = True) -> alt.LayerChart:
    """One line per column. series maps a column to its (label, color).

    extra holds more marks to draw on the same chart.
    """
    labels = {column: label for column, (label, _) in series.items()}
    long = df.rename(columns=labels).melt(x, list(labels.values()), "Series", "Value")
    color = alt.Color("Series:N", scale=alt.Scale(
        domain=list(labels.values()), range=[c for _, c in series.values()]),
        legend=alt.Legend() if legend and len(series) > 1 else None)
    hover = alt.selection_point(fields=[x], nearest=True, on="pointerover", empty=False)

    line = alt.Chart(long).mark_line(strokeWidth=2).encode(
        x=alt.X(f"{x}:T", title=None, axis=x_axis),
        y=alt.Y("Value:Q", title=y_title, scale=alt.Scale(zero=False, nice=True),
                axis=alt.Axis(format=",.0f", tickCount=5)),
        color=color)
    points = line.mark_point(size=70, filled=True, stroke="#ffffff", strokeWidth=2).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0)))
    # Column names, not labels: an apostrophe in a field name stops the chart from drawing.
    rule = alt.Chart(df).mark_rule(color="#c2c2c2").encode(
        x=f"{x}:T",
        opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip(f"{x}:T", title="Time", format=tooltip_format)]
        + [alt.Tooltip(f"{column}:Q", title=label, format=",.0f")
           for column, label in labels.items()],
    ).add_params(hover)
    return alt.layer(rule, line, points, *(extra or [])).properties(height=height)


def bars(df: pd.DataFrame, title: str) -> alt.LayerChart:
    """Average miss by method. The model is blue and everything it is compared with is gray."""
    base = alt.Chart(df).encode(
        y=alt.Y("Method:N", sort=None, title=None,
                axis=alt.Axis(labelLimit=260, labelColor=INK, ticks=False, domain=False)),
        x=alt.X("Miss:Q", title=None, axis=None, scale=alt.Scale(zero=True)),
        tooltip=["Method:N", alt.Tooltip("Miss:Q", title="Average miss (MWh)", format=",.0f")])
    bar = base.mark_bar(size=22, cornerRadiusEnd=4).encode(
        color=alt.condition("datum.Model", alt.value(MODEL), alt.value("#c2c2c2")))
    label = base.mark_text(align="left", dx=6, color=INK, fontSize=13).encode(
        text=alt.Text("Miss:Q", format=",.0f"))
    return alt.layer(bar, label).properties(height=44 * len(df), title=title)
