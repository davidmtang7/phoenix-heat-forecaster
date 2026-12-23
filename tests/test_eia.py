from datetime import date

import pytest
import requests
import responses

from phx_heat.extract import eia

DAY = date(2025, 7, 1)


def row(hour, value="8000", series="D"):
    return {"period": f"2025-07-01T{hour:02d}", "respondent": "SRP", "type": series,
            "value": value, "value-units": "megawatthours"}


def reply(rows, total=None):
    responses.get(eia.URL, json={"response": {
        "total": str(len(rows) if total is None else total), "data": rows}})


@responses.activate
def test_follows_pages_until_every_row_arrives():
    reply([row(0), row(1)], total=3)
    reply([row(2)], total=3)
    df = eia.fetch_srp_demand(DAY, DAY, "key")
    assert list(df["period_utc"].dt.hour) == [0, 1, 2]
    assert responses.calls[1].request.params["offset"] == "2"


@responses.activate
def test_keeps_blanks_and_spikes():
    reply([row(0, None), row(1, "70313")])
    df = eia.fetch_srp_demand(DAY, DAY, "key")
    assert df["value_mwh"].isna().tolist() == [True, False]
    assert df["value_mwh"][1] == 70313.0


@responses.activate
def test_missing_rows_are_an_error():
    reply([row(0)], total=2)
    reply([], total=2)
    with pytest.raises(RuntimeError, match="said 2 rows but sent 1"):
        eia.fetch_srp_demand(DAY, DAY, "key")


@responses.activate
def test_retries_temporary_failures(no_waiting):
    responses.get(eia.URL, status=503)
    responses.get(eia.URL, status=429)
    reply([row(0)])
    assert len(eia.fetch_srp_demand(DAY, DAY, "key")) == 1
    assert no_waiting == [1, 2]


@responses.activate
def test_bad_request_fails_at_once_and_hides_the_key():
    responses.get(eia.URL, status=403, body="bad key SECRET")
    with pytest.raises(RuntimeError) as error:
        eia.fetch_srp_demand(DAY, DAY, "SECRET")
    assert len(responses.calls) == 1
    assert "SECRET" not in str(error.value)


@responses.activate
def test_connection_errors_hide_the_key(caplog):
    responses.get(eia.URL, body=requests.ConnectionError("url?api_key=SECRET"))
    with pytest.raises(RuntimeError) as error:
        eia.fetch_srp_demand(DAY, DAY, "SECRET")
    assert len(responses.calls) == 5
    assert "SECRET" not in str(error.value) + caplog.text
