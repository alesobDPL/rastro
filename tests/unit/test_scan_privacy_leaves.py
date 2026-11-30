from tests.integration.test_scan_e2e import _payload_haystacks


def test_payload_haystacks_ignore_keys():
    haystacks = _payload_haystacks('{"level": "high"}')

    assert haystacks == ["high"]
    assert all("leve" not in haystack for haystack in haystacks)


def test_payload_haystacks_retain_raw_values():
    haystacks = _payload_haystacks(
        '{"columns": [{"masked_samples": ["xx plantado-9f3 xx"], "reason": "plantado-9f3"}]}'
    )

    assert haystacks == ["xx plantado-9f3 xx", "plantado-9f3"]
    assert any("plantado-9f3" in haystack for haystack in haystacks)


def test_payload_haystacks_convert_numbers_to_text():
    assert _payload_haystacks('{"n": 1234567}') == ["1234567"]


def test_payload_haystacks_ignore_booleans_and_null():
    assert _payload_haystacks('{"flag": true, "x": null, "t": "texto"}') == ["texto"]
