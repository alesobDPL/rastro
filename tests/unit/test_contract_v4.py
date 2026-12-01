import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from rastro.models import Scan
from tests.unit.report.scans import make_scan, make_table

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"


def test_scan_serializes_as_v4():
    scan = make_scan(make_table())
    assert json.loads(scan.to_json())["schema_version"] == "4"
    assert Scan.from_json(scan.to_json()) == scan


def test_v4_accepts_mysql():
    document = json.loads(make_scan(make_table()).to_json())
    document["source"]["engine"] = "mysql"
    assert Scan.model_validate(document).source.engine == "mysql"


@pytest.mark.parametrize("engine", ["mariadb", "sqlite"])
def test_v4_rejects_other_engines(engine):
    document = json.loads(make_scan(make_table()).to_json())
    document["source"]["engine"] = engine
    with pytest.raises(ValidationError, match=r"source\.engine"):
        Scan.model_validate(document)


@pytest.mark.parametrize("version", ["3", "5"])
def test_scan_rejects_versions_other_than_v4(version):
    document = json.loads(make_scan(make_table()).to_json())
    document["schema_version"] = version
    with pytest.raises(ValidationError, match="schema_version"):
        Scan.model_validate(document)


def test_v4_schema_matches_serialized_model():
    expected = json.dumps(Scan.model_json_schema(by_alias=True), indent=2) + "\n"
    actual = (SCHEMAS / "scan-v4.schema.json").read_bytes().replace(b"\r\n", b"\n")
    assert actual == expected.encode("utf-8")


def test_v4_schema_only_updates_version_and_engine():
    v3 = json.loads((SCHEMAS / "scan-v3.schema.json").read_bytes())
    v4 = json.loads((SCHEMAS / "scan-v4.schema.json").read_bytes())
    version = v3["properties"]["schema_version"]
    engine = v3["$defs"]["Source"]["properties"]["engine"]
    assert version["const"] == "3"
    assert engine.pop("const") == "postgresql"
    version.update(const="4", default="4")
    engine["enum"] = ["postgresql", "mysql"]
    assert v4 == v3
