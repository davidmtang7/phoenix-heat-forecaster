from io import BytesIO

import boto3
import pandas as pd
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from phx_heat.io_s3 import overwrite_partitions


@pytest.fixture
def s3(monkeypatch):
    """A pretend S3 that lives in memory, so tests never touch the real bucket."""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "fake")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "fake")
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="test-bucket")
        yield client


def test_second_write_replaces_its_day_and_leaves_others(s3):
    first = pd.DataFrame({"x": [1, 2, 3], "dt": ["2025-07-01", "2025-07-01", "2025-07-02"]})
    assert overwrite_partitions(first, s3, "test-bucket", "raw/t", "dt") == 2
    second = pd.DataFrame({"x": [9], "dt": ["2025-07-01"]})
    overwrite_partitions(second, s3, "test-bucket", "raw/t", "dt")

    saved = {}
    for item in s3.list_objects_v2(Bucket="test-bucket")["Contents"]:
        body = s3.get_object(Bucket="test-bucket", Key=item["Key"])["Body"].read()
        saved[item["Key"]] = list(pd.read_parquet(BytesIO(body))["x"])
    assert saved == {
        "raw/t/dt=2025-07-01/data.parquet": [9],
        "raw/t/dt=2025-07-02/data.parquet": [3],
    }


def test_failed_upload_is_not_hidden(s3):
    df = pd.DataFrame({"x": [1], "dt": ["2025-07-01"]})
    with pytest.raises(ClientError):
        overwrite_partitions(df, s3, "no-such-bucket", "raw/t", "dt")
