"""G9.18: uk-data against a small fixture database (the real 2.8 GB file is the owner's and never in a test)."""
import json
import sqlite3

import pytest

from fieldkit.brain import paths, ukdata


@pytest.fixture()
def db(tmp_path, monkeypatch):
    f = tmp_path / "uk.db"
    c = sqlite3.connect(f)
    c.execute("create table ONSPD_FEB_2026_UK (pcds text, lad25cd text, lat real)")
    c.execute("create index i on ONSPD_FEB_2026_UK(pcds)")
    c.execute("insert into ONSPD_FEB_2026_UK values ('AB1 0AA','S12000033',57.1)")
    c.execute("create table Underground_Stations (NAME text, NETWORK text)")
    c.executemany("insert into Underground_Stations values (?,?)", [("Kings Cross St Pancras", "LU"), ("Bank", "LU")])
    c.execute("create table WD_names_and_codes_UK_as_at_05_25 (WD25CD text, WD25NM text)")
    c.execute("insert into WD_names_and_codes_UK_as_at_05_25 values ('S13002843','Aberdeen Central')")
    c.commit()
    c.close()
    monkeypatch.setenv("FIELDKIT_UK_DB", str(f))
    return f


def test_postcode_any_spacing_and_case_names_its_source(db):
    c = ukdata.connect()
    for q in ("ab1 0aa", "AB10AA", "AB1   0AA"):
        h = ukdata.find(c, q.split())
        assert h and h[0]["row"]["lad25cd"] == "S12000033"
        assert "Office for National Statistics" in h[0]["publisher"] and "Open Government" in h[0]["licence"]


def test_place_name_and_exact_code(db):
    c = ukdata.connect()
    h = ukdata.find(c, ["kings", "cross"])
    assert [x["table"] for x in h] == ["Underground_Stations"]
    assert "Transport for London" in h[0]["publisher"]
    assert ukdata.find(c, ["S13002843"])[0]["row"]["WD25NM"] == "Aberdeen Central"
    assert ukdata.find(c, ["nowhere", "at", "all"]) == []


def test_get_checks_names_and_never_builds_sql_from_input(db):
    c = ukdata.connect()
    assert ukdata.get(c, "Underground_Stations", ["NAME=Bank"])[0]["row"]["NETWORK"] == "LU"
    with pytest.raises(KeyError):
        ukdata.get(c, "Underground_Stations; drop table x")
    with pytest.raises(KeyError):
        ukdata.get(c, "Underground_Stations", ['NAME" or 1=1 --=x'])


def test_database_is_read_only(db):
    c = ukdata.connect()
    with pytest.raises(sqlite3.OperationalError):
        c.execute("insert into Underground_Stations values ('x','y')")


def test_main_exit_codes_and_json(db, capsys):
    assert ukdata.main(["find", "AB1 0AA", "--json"]) == 0
    assert json.loads(capsys.readouterr().out.split("NEXT:")[0])[0]["table"] == "ONSPD_FEB_2026_UK"
    assert ukdata.main(["find", "zzzz"]) == 3
    assert ukdata.main(["get", "no_such_table"]) == 2
    assert ukdata.main(["tables", "Underground"]) == 0


def test_missing_file_is_a_plain_message_not_a_crash(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_UK_DB", str(tmp_path / "none.db"))
    assert ukdata.main(["tables"]) == 3
    assert "FIELDKIT_UK_DB" in capsys.readouterr().err


def test_path_order_env_then_local_then_home(tmp_path):
    assert paths.uk_db(local={"uk_db": str(tmp_path / "a.db")}, env={}) == tmp_path / "a.db"
    assert paths.uk_db(local={}, env={"FIELDKIT_UK_DB": str(tmp_path / "b.db")}) == tmp_path / "b.db"
    assert paths.uk_db(local={"root": str(tmp_path)}, env={}) == (
        tmp_path / "UK.Geospatial.and.Demographic.DB" / "UK.Geospatial.and.Demographic.db")
    assert paths.root(local={}, env={"FIELDKIT_BRAIN_DIR": str(tmp_path)}) == tmp_path
