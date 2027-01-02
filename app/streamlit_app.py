"""Phoenix Heat Forecaster dashboard.

    streamlit run app/streamlit_app.py
"""
from datetime import timedelta

import altair as alt
import pandas as pd
import streamlit as st

from charts import GUESS, INK, MODEL, MUTED, REAL, SRP, bars, finish, lines
from data import load, load_metrics

REPO = "https://github.com/davidmtang7/phoenix-heat-forecaster"
DAY_AXIS = alt.Axis(format="%a %b %-d", tickCount="day", grid=False)
HOUR_AXIS = alt.Axis(format="%-I %p", tickCount=8, grid=False)
HOUR_FORMAT = "%a %b %-d, %-I %p"


def show(chart: alt.Chart) -> None:
    with st.container(border=True):
        st.altair_chart(finish(chart), width="stretch", theme=None)


def when(time: pd.Timestamp) -> str:
    return f"{time:%a %b} {time.day}, {time.hour % 12 or 12} {time:%p}"


def next_week() -> None:
    st.title("Phoenix power demand: next 7 days")
    st.write("Predicted hourly demand for Salt River Project (SRP), which powers much of the "
             "Phoenix area. Hotter weather means more air conditioning, and more demand.")
    forecast = load("forecast")
    made = forecast["run_ts_utc"].iloc[0] - timedelta(hours=7)
    now = pd.Timestamp.now("America/Phoenix").tz_localize(None)
    if now - made > timedelta(hours=36):
        st.warning(f"This forecast is out of date. It was made {when(made)}.", icon="⚠️")

    choice = st.segmented_control("Show", ["Next 7 days", "Next 24 hours"], default="Next 7 days",
                                  required=True, label_visibility="collapsed")
    week = choice == "Next 7 days"
    rows = forecast[forecast["forecast"] == ("7_day" if week else "24_hour")]
    peak = rows.loc[rows["predicted_mwh"].idxmax()]
    hottest = rows.loc[rows["temp_f"].idxmax()]
    a, b, c = st.columns(3)
    for column, label, value, note in [
        (a, "Highest predicted demand", mwh(peak["predicted_mwh"]), when(peak["ts_local"])),
        (b, "Highest temperature", f"{hottest['temp_f']:.0f}°F", when(hottest["ts_local"])),
        (c, "Forecast made", f"{made:%b} {made.day}",
         f"{made.hour % 12 or 12}:{made:%M %p}, updated daily"),
    ]:
        with column.container(border=True):
            st.metric(label, value)
            st.caption(note)

    axis = DAY_AXIS if week else HOUR_AXIS
    st.subheader("Predicted demand")
    show(lines(rows, "ts_local", {"predicted_mwh": ("Predicted demand", MODEL)}, "MWh per hour",
               axis, HOUR_FORMAT))
    st.subheader("Forecast temperature")
    show(lines(rows, "ts_local", {"temp_f": ("Temperature", MUTED)}, "°F", axis, HOUR_FORMAT, 180))
    st.info("**These live numbers can't be checked yet.** SRP's reported demand has looked too "
            "low since March 2026, so the model starts from SRP's own forecasts for past hours. "
            "See *Data problems*.", icon="ℹ️")
    with st.expander("See the numbers"):
        st.dataframe(rows[["ts_local", "predicted_mwh", "temp_f"]], hide_index=True,
                     width="stretch", column_config={
            "ts_local": st.column_config.DatetimeColumn("Phoenix time", format="MMM D, h a"),
            "predicted_mwh": st.column_config.NumberColumn("Predicted MWh", format="%.0f"),
            "temp_f": st.column_config.NumberColumn("Temperature °F", format="%.0f")})


def replay() -> None:
    st.title("Replay: predictions next to what happened")
    choice = st.segmented_control("Week", ["Last 7 days", "August 2025 heat wave"],
                                  default="Last 7 days", required=True,
                                  label_visibility="collapsed")
    if choice == "Last 7 days":
        replay_last_week()
    else:
        replay_heat_wave()


def replay_last_week() -> None:
    week = load("last_week")
    if week.empty:
        st.info("No saved forecast has any reported demand to compare with yet.", icon="ℹ️")
        return
    made = week["run_ts_utc"].iloc[0] - timedelta(hours=7)
    st.write(f"The 7-day forecast saved on {when(made)}, next to SRP's own day-ahead forecast for "
             "the same hours. It moves forward with each daily run.")
    if len(week) < 168:
        st.info(f"Forecasts have only been saved since {made:%B} {made.day}, {made.year}, so this "
                f"shows the first {len(week)} of 168 hours.", icon="ℹ️")
    st.warning("**This compares two forecasts, so it doesn't show how accurate the model is.** "
               "SRP's reported demand has looked too low since March 2026, so its lines start "
               "turned off. The model also starts from SRP's forecasts from a week or two "
               "earlier, so some agreement is expected. See *Data problems*.", icon="⚠️")
    a, b, c = st.columns(3)
    a.metric("Avg gap: SRP's forecast", mwh(average_gap(week, "srp_forecast_mwh")), border=True)
    b.metric("Avg gap: reported demand", mwh(average_gap(week, "demand_mwh")), border=True)
    c.metric("Hottest hour", f"{week['temp_f'].max():.0f}°F", border=True)
    demand_chart(week, {
        "predicted_mwh": ("Model", MODEL), "srp_forecast_mwh": ("SRP's forecast", SRP),
        "demand_mwh": ("Reported demand", REAL),
        "lag_168h_mwh": ("Reported the week before", GUESS)},
        start_with=["predicted_mwh", "srp_forecast_mwh"])
    missing = week["srp_forecast_mwh"].isna().sum()
    if missing:
        st.caption(f"SRP's forecast is missing for {missing} of these hours, so its line has a "
                   "gap. Those hours are left out of the average gap from SRP's forecast.")
    daily_peaks(week, "srp_forecast_mwh", "SRP's forecast peak MWh")


def replay_heat_wave() -> None:
    st.write("What the model would have predicted just before August 2-8, 2025, next to what "
             "really happened. It only gets the weather forecasts and demand that were "
             "available at the time.")
    week = load("replay")
    guess_miss = (week["lag_168h_mwh"] - week["demand_mwh"]).abs().mean()
    a, b, c = st.columns(3)
    a.metric("Model's average miss", mwh(average_gap(week, "demand_mwh")), border=True)
    b.metric("Copying the week before", mwh(guess_miss), border=True)
    c.metric("Hottest hour", f"{week['temp_f'].max():.0f}°F", border=True)
    demand_chart(week, {
        "predicted_mwh": ("Model", MODEL), "demand_mwh": ("Real demand", REAL),
        "lag_168h_mwh": ("Same hour the week before", GUESS)})
    daily_peaks(week, "demand_mwh", "Real peak MWh")
    st.caption("This week was chosen because it had the hottest daily highs in the test period, "
               "not because of how well the model did.")


def mwh(value: float) -> str:
    return f"{value:,.0f} MWh"


def average_gap(week: pd.DataFrame, column: str) -> float:
    """How far the model is from this column, in a typical hour."""
    return (week["predicted_mwh"] - week[column]).abs().mean()


def demand_chart(week: pd.DataFrame, series: dict[str, tuple[str, str]],
                 start_with: list[str] | None = None) -> None:
    """A chart with one button per line. The colored dots on the buttons are its legend."""
    st.subheader("Demand")
    chosen = st.pills(
        "Lines to show", list(series), selection_mode="multi", default=start_with or list(series),
        format_func=lambda column: f':color[●]{{foreground="{series[column][1]}"}} '
                                   f"{series[column][0]}")
    shown = {column: line for column, line in series.items() if column in chosen}
    if shown:
        show(lines(week, "ts_local", shown, "MWh per hour", DAY_AXIS, HOUR_FORMAT, 380,
                   legend=False))
    else:
        st.info("Pick at least one line to show.", icon="ℹ️")


def daily_peaks(week: pd.DataFrame, compare_with: str, title: str) -> None:
    day = week["ts_local"].dt.normalize()
    full_days = week[week[compare_with].groupby(day).transform("count") == 24]
    if full_days.empty:
        return
    st.subheader("Daily peaks")
    daily = full_days.groupby(day).agg(
        high=("temp_f", "max"), model=("predicted_mwh", "max"),
        other=(compare_with, "max")).reset_index()
    daily["difference"] = daily["model"] - daily["other"]
    whole = st.column_config.NumberColumn
    st.dataframe(daily, hide_index=True, width="stretch", column_config={
        "ts_local": st.column_config.DatetimeColumn("Day", format="ddd MMM D"),
        "high": whole("High °F", format="%.0f"),
        "model": whole("Model's peak MWh", format="%.0f"),
        "other": whole(title, format="%.0f"),
        "difference": whole("Difference MWh", format="%+.0f")})
    if len(full_days) < len(week):
        st.caption("Only full days are listed.")


def accuracy() -> None:
    st.title("How accurate is it?")
    st.write("The average miss on March 2025 to February 2026, which the model never learned "
             "from. Shorter bars are better.")
    choice = st.segmented_control("Hours", ["Days that reached 110°F", "All hours"], required=True,
                                  default="Days that reached 110°F", label_visibility="collapsed")
    key = "all_hours" if choice == "All hours" else "days_110f"
    metrics = load_metrics()
    for name, title, guess, guess_name in [
        ("7_day", "7 days ahead", "copy_last_week", "Copy the same hour last week"),
        ("24_hour", "24 hours ahead", "copy_starting_point", "Copy the same hour yesterday"),
    ]:
        scores = metrics[name]
        model, simple = scores["lightgbm"]["weather_forecast"][key], scores[guess][key]
        table = pd.DataFrame({
            "Method": [guess_name, "Linear regression", "This model (LightGBM)"],
            "Miss": [simple, scores["linear"]["weather_forecast"][key], model],
            "Model": [False, False, True]})
        st.subheader(f"{title}: {1 - model / simple:.0%} less error than the simple guess")
        show(bars(table, "Average miss, MWh per hour"))
    st.markdown("""
**How the test was kept fair**
- The test months come after every month the model learned from.
- The model was given the weather forecast from that time, not the weather that really happened.
- It only used demand that would have been published by then.

**What to keep in mind**
- The hot-day results rest on 23 days in one summer.
- The test months were scored three times, once for each version of the model. Changes were
  chosen using earlier years.
- The live forecast uses the same recipe, retrained on newer data, so these scores don't
  describe it exactly.
""")


def heat() -> None:
    st.title("How heat drives demand")
    curve = load("heat_curve")
    hot = curve.loc[(curve["temp_f"] - 110).abs().idxmin(), "median_mwh"]
    mild = curve.loc[(curve["temp_f"] - 70).abs().idxmin(), "median_mwh"]
    st.write(f"Demand is lowest between about 50°F and 70°F and rises a little when it's cold. "
             f"Above 75°F, air conditioning takes over: a typical hour at 110°F uses "
             f"**{hot / mild:.1f} times** as much electricity as one at 70°F.")
    x = alt.X("temp_f:Q", title="Temperature, °F", scale=alt.Scale(nice=False, zero=False),
              axis=alt.Axis(grid=False))
    band = alt.Chart(curve).mark_area(color=REAL, opacity=0.18).encode(
        x=x, y=alt.Y("low_mwh:Q", title="MWh per hour", axis=alt.Axis(format=",.0f")),
        y2="high_mwh:Q")
    line = alt.Chart(curve).mark_line(color=REAL, strokeWidth=2).encode(x=x, y="median_mwh:Q")
    hover = alt.selection_point(fields=["temp_f"], nearest=True, on="pointerover", empty=False)
    rule = alt.Chart(curve).mark_rule(color="#c2c2c2").encode(
        x=x, opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip("temp_f:Q", title="Temperature from", format=".0f"),
                 alt.Tooltip("median_mwh:Q", title="Typical MWh", format=",.0f"),
                 alt.Tooltip("low_mwh:Q", title="Low (10th percentile)", format=",.0f"),
                 alt.Tooltip("high_mwh:Q", title="High (90th percentile)", format=",.0f"),
                 alt.Tooltip("hours:Q", title="Hours", format=",")]).add_params(hover)
    show(alt.layer(band, rule, line).properties(height=400))
    st.caption("Real demand from January 2023 to February 2026. The line is the typical hour, and "
               "the shaded area holds the middle 80% of hours at each temperature. Temperatures "
               "are weather-model estimates for Sky Harbor Airport.")


def problems() -> None:
    st.title("Data problems")
    st.write("Real data is messy. These are the problems found in this project, and what was "
             "done about each one.")
    st.subheader("SRP's reported demand looks too low since March 2026")
    check = load("data_check")
    gap = 1 - check["reported_mwh"].iloc[-1] / check["srp_forecast_mwh"].iloc[-1]
    st.write("Reported demand used to run slightly above SRP's own day-ahead forecast. Since "
             "March 2026 it has been below it every month. The gap was small at first and is "
             f"**{gap:.0%}** in the latest month. Demand at neighboring utility APS did not "
             "drop, which points to a reporting problem, though that isn't confirmed.")
    start = pd.DataFrame({"month": [pd.Timestamp("2026-03-01")], "label": ["March 2026"]})
    mark = alt.Chart(start).mark_rule(color=INK, strokeDash=[4, 4]).encode(x="month:T")
    text = alt.Chart(start).mark_text(align="left", dx=6, dy=6, color=INK, fontSize=12).encode(
        x="month:T", y=alt.value(0), text="label:N")
    show(lines(check, "month", {
        "srp_forecast_mwh": ("SRP's own forecast", SRP),
        "reported_mwh": ("Reported demand", REAL)},
        "Average MWh per hour", alt.Axis(format="%b %Y", tickCount=8, grid=False), "%B %Y", 340, [mark, text]))
    st.markdown("""
**What was done:** data from March 2026 on is never used to train or score the model. Live
predictions start from SRP's own forecasts for past hours instead.

**Other problems**

| Problem | What was done |
|---|---|
| 20 impossible spikes, up to 70,313 MWh. The real peak is 9,283. | Blanked |
| 4 sudden one-hour drops, to less than half of the hours around them | Blanked |
| About 240 missing hours, mostly full days | Left blank, never guessed |
| Weather forecasts run warmer or colder than the weather history | Corrected by their average miss over the past 30 days |
""")


st.set_page_config(page_title="Phoenix Heat Forecaster", page_icon="🌡️", layout="centered")
page = st.navigation([
    st.Page(next_week, title="Next 7 days", icon=":material/calendar_month:", default=True),
    st.Page(replay, title="Replay", icon=":material/history:"),
    st.Page(accuracy, title="Accuracy", icon=":material/target:"),
    st.Page(heat, title="Heat and demand", icon=":material/thermostat:"),
    st.Page(problems, title="Data problems", icon=":material/report:"),
])
st.sidebar.markdown(f"[Code and details on GitHub]({REPO})")
st.sidebar.caption("Data: U.S. Energy Information Administration and Open-Meteo. "
                   "Not affiliated with SRP.")
page.run()
