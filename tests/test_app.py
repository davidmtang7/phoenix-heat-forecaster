"""Open every dashboard page with small made-up files, and fail if one shows an error."""
import sys

import altair as alt
import boto3
import pandas as pd
import pytest
from moto import mock_aws
from streamlit.testing.v1 import AppTest
from streamlit.util import calc_hash

from phx_heat.config import ROOT

HOURS = pd.date_range("2025-08-02", periods=168, freq="h")
FILES = {
    "forecast": pd.concat([pd.DataFrame({
        "forecast": name, "ts_local": HOURS[:n], "predicted_mwh": 5000.0, "temp_f": 100.0,
        "run_ts_utc": pd.Timestamp("2025-08-02 13:00")})
        for name, n in {"7_day": 168, "24_hour": 24}.items()]),
    "replay": pd.DataFrame({"ts_local": HOURS, "demand_mwh": 5000.0, "predicted_mwh": 5100.0,
                            "lag_168h_mwh": 4500.0, "temp_f": 110.0}),
    "last_week": pd.DataFrame({
        "ts_local": HOURS[:100], "run_ts_utc": pd.Timestamp("2025-08-02 06:30"),
        "demand_mwh": [None] + [3000.0] * 99, "predicted_mwh": 5100.0, "lag_168h_mwh": 3200.0,
        "srp_forecast_mwh": [5000.0] * 76 + [None] * 24, "temp_f": 70.0}),
    "heat_curve": pd.DataFrame({"temp_f": [70.0, 110.0], "hours": 50, "low_mwh": 2000.0,
                                "median_mwh": [3000.0, 7500.0], "high_mwh": 9000.0}),
    "data_check": pd.DataFrame({"month": pd.to_datetime(["2026-02-01", "2026-03-01"]),
                                "reported_mwh": 3000.0, "srp_forecast_mwh": 3500.0}),
}


@pytest.fixture
def app(monkeypatch):
    # Streamlit's test tool checks for the result about 1,000 times a second, which starves the
    # page of running time. Switching between the two sooner cuts 20+ seconds to about 2.
    before = sys.getswitchinterval()
    sys.setswitchinterval(0.0001)
    monkeypatch.syspath_prepend(str(ROOT / "app"))
    import data
    monkeypatch.setattr(data, "load", FILES.__getitem__)
    yield AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=20)
    for name in ("data", "charts"):
        sys.modules.pop(name, None)
    sys.setswitchinterval(before)


@pytest.mark.parametrize("page, title", [
    ("", "next 7 days"), ("replay", "Replay"), ("accuracy", "How accurate"),
    ("heat", "How heat drives"), ("problems", "Data problems")])
def test_page_opens(app, page, title):
    app._page_hash = calc_hash(page)  # pages made from functions have no file to switch to
    app.run()
    assert not app.exception
    assert title in app.title[0].value


def test_replay_opens_on_last_week_and_can_switch_to_the_heat_wave(app):
    app._page_hash = calc_hash("replay")
    app.run()
    assert "doesn't show how accurate" in app.warning[0].value
    assert "first 100 of 168 hours" in app.info[0].value
    assert [m.value for m in app.metric][:2] == ["100 MWh", "2,100 MWh"]
    app.button_group[0].set_value("August 2025 heat wave").run()
    assert not app.exception
    assert not app.warning
    assert app.metric[0].value == "100 MWh"


def test_replay_lines_start_without_the_bad_data_and_can_be_changed(app):
    def drawn():
        charts = app.get("arrow_vega_lite_chart") or app.get("vega_lite_chart")
        return [name for name in ("Model", "SRP's forecast", "Reported demand",
                                  "Reported the week before")
                if f'"{name}"' in charts[0].proto.spec] if charts else []

    app._page_hash = calc_hash("replay")
    app.run()
    assert drawn() == ["Model", "SRP's forecast"]
    assert any("missing for 24 of these hours" in note.value for note in app.caption)
    app.button_group[1].set_value(["predicted_mwh", "demand_mwh"]).run()
    assert drawn() == ["Model", "Reported demand"]
    app.button_group[1].set_value([]).run()
    assert not app.exception
    assert drawn() == []
    assert "at least one line" in app.info[-1].value


def test_a_label_with_an_apostrophe_still_draws(app):
    import charts
    spec = charts.lines(FILES["data_check"], "month", {"reported_mwh": ("SRP's demand", "#000")},
                        "MWh", alt.Axis(), "%B").to_dict()
    fields = [tip["field"] for layer in spec["layer"]
              for tip in layer["encoding"].get("tooltip", [])]
    assert fields == ["month", "reported_mwh"]


@mock_aws
def test_files_load_from_s3_when_there_is_a_key(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "app"))
    import data
    s3 = boto3.client("s3", region_name="us-east-2")
    s3.create_bucket(Bucket="test-bucket", CreateBucketConfiguration={"LocationConstraint": "us-east-2"})
    s3.put_object(Bucket="test-bucket", Key="app/heat_curve.parquet",
                  Body=FILES["heat_curve"].to_parquet(index=False))
    keys = {"AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "y", "S3_BUCKET": "test-bucket"}
    monkeypatch.setattr(data, "secret", keys.get)
    data.load.clear()
    pd.testing.assert_frame_equal(data.load("heat_curve"), FILES["heat_curve"])
    sys.modules.pop("data")
