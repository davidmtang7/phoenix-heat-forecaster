import pandas as pd

from phx_heat.io_local import overwrite_partitions


def test_second_write_replaces_its_day_and_leaves_others(tmp_path):
    first = pd.DataFrame({"x": [1, 2, 3], "dt": ["2025-07-01", "2025-07-01", "2025-07-02"]})
    assert overwrite_partitions(first, tmp_path, "dt") == 2
    overwrite_partitions(pd.DataFrame({"x": [9], "dt": ["2025-07-01"]}), tmp_path, "dt")
    saved = pd.read_parquet(tmp_path)
    assert sorted(saved["x"]) == [3, 9]
