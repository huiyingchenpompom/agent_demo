from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from aftercare.api import create_app
from aftercare.diagnosis import pixels
from local_ai.trace import capture


@pytest.mark.parametrize("hour,finding", [(11, "convert_zero"), (12, "raw_zero"), (13, "preview_zero"),
                                         (14, "unaligned"), (15, "unresolved")])
def test_web_frame_statistics(tmp_path, hour, finding):
    with TestClient(create_app(tmp_path / "demo.db")) as client, capture() as calls:
        r = client.post("/chat", json={"message": f"诊断 CAM-1002 {hour}点 预览黑屏"})
        assert r.status_code == 200
        result = r.json()
        assert calls == [] and result["trace"][2:4] == ["read_logs", "read_frame_stats"]
        row = result["evidence"][1]
        assert row["finding"] == finding and row["id"] == f"F{hour}0"
        assert result["diagnosis"]["stop"] == ("frame_unavailable" if hour == 14 else "complete")


def test_ignore_stride_padding_and_restrict_scope():
    raw, converted, _ = pixels.sample(110)
    assert pixels.stats(raw) == {"min": 0, "max": 208, "mean": 100, "zero": .125, "stride": 6, "channels": 1}
    assert pixels.stats(converted)["zero"] == 1
    assert not pixels.inspect("CAM-1001", 11, 110)
    assert not pixels.inspect("CAM-1002", 12, 110)
    for bad in [replace(raw, stride=3), replace(raw, data=b"")]:
        with pytest.raises(ValueError):
            pixels.stats(bad)


def test_corrupt_buffer(monkeypatch):
    raw, a, b = pixels.sample(110)
    monkeypatch.setitem(pixels.CAPTURES, ("CAM-1002", 11, 110), [replace(raw, fmt="unknown"), a, b])
    assert pixels.inspect("CAM-1002", 11, 110)[0]["finding"] == "invalid_layout"
