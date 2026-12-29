import dataclasses
import datetime
import json
import os
import uuid
from decimal import Decimal
from pathlib import Path

import pytest

import dipage_export as d

UTC = datetime.UTC
SQUARE = [[7.0, 51.0], [7.1, 51.0], [7.1, 51.1], [7.0, 51.0]]


def product(**changes):
    return dataclasses.replace(d.Product("Beispiel A", "012345-00", Decimal("1.25"), "l/ha"), **changes)


def site(**changes):
    return dataclasses.replace(d.Site("Am Hof", d.Size(Decimal("4.25")), [d.FieldBlock("DENWLI0512345678")]), **changes)


def treatment(**changes):
    return dataclasses.replace(d.Treatment("1", site(), d.Size(3.5), d.Crop("Winterweichweizen", "TRZAW"), 2026, [product()]), **changes)


def application(**changes):
    return dataclasses.replace(d.Application("17", datetime.datetime(2026, 4, 20, 16, 30, tzinfo=UTC), datetime.date(2026, 4, 20),
                                             [d.Operator("Muster", "Erika")], [treatment()]), **changes)


def record(**changes):
    result, = d.make_records([application(**changes)])
    return result


def check(records):
    """Against the schema of the JKI, if there is a copy: it has no licence, so it is not part of this repository."""
    path = os.environ.get("DIPAGE_SCHEMA")
    if path:
        import jsonschema
        validator = jsonschema.Draft202012Validator(json.loads(Path(path).read_text(encoding="utf-8")), format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)
        assert [f"{e.json_path}: {e.message}" for r in records for e in validator.iter_errors(r)] == []


@pytest.fixture(autouse=True)
def every_record_fits_the_schema(monkeypatch):
    original = d.make_records

    def make_records(applications):
        records = original(applications)
        check(json.loads(json.dumps(records)))
        return records
    monkeypatch.setattr(d, "make_records", make_records)


FULL = {"start_time": datetime.time(7, 45), "notes": "Indikation: Blattläuse", "operators": [d.Operator("Muster", "Erika", "Betriebsleiterin")],
        "treatments": [treatment(crop=d.Crop("Winterweichweizen", "TRZAW", "37", "39"), description="Vorgewende")]}


@pytest.mark.parametrize("path, value", [
    ("anwender", [{"nachname": "Muster", "vorname": "Erika", "zusatz": "Betriebsleiterin"}]),
    ("pflanzenschutzmittel", {"handelsname": "Beispiel A", "zulassungsnummer": "012345-00"}),
    ("aufwandmenge", {"einheit_wert": 1.25, "einheit_kode": "l/ha"}),
    ("anwendung_zeitpunkt", {"datum": "2026-04-20", "uhrzeit": "07:45:00+02:00"}),
    ("kulturart", {"name": "Winterweichweizen", "eppo_code": "TRZAW", "bbch": {"von": "37", "bis": "39"}}),
    ("jahr", "2026"), ("datensatz_format_version", "1.0.0"), ("notizen", "Indikation: Blattläuse"),
    ("datensatz_erstellung_zeitpunkt", "2026-04-20T16:30:00.000Z"),
    ("art_der_verwendung", {"bereich": "freiland", "art": "kulturland"}),
    ("behandeltes_objekt", {"typ": "behandelte_flaeche", "groesse_einheit": {"einheit_wert": 3.5, "einheit_kode": "ha"}, "beschreibung": "Vorgewende"}),
    ("behandlungsort", [{"standort_kennung_art": "invekos_id", "standort_kennung_wert": {"flik": "DENWLI0512345678"}, "standort_groesse_art": "flaeche",
                         "standort_groesse_einheit": {"einheit_wert": 4.25, "einheit_kode": "ha"}, "bezeichnung": "Am Hof"}]),
])
def test_every_field(path, value):
    assert record(**FULL)[path] == value


def test_optional_fields_are_left_out():
    r = record(treatments=[treatment(products=[product(registration_number="")])])
    assert "notizen" not in r and "bbch" not in r["kulturart"] and "uhrzeit" not in r["anwendung_zeitpunkt"]
    assert "zulassungsnummer" not in r["pflanzenschutzmittel"] and "beschreibung" not in r["behandeltes_objekt"]


def test_single_growth_stage():
    assert record(treatments=[treatment(crop=d.Crop("Weizen", "TRZAW", "55"))])["kulturart"]["bbch"] == {"von": "55", "bis": "55"}


def test_time_in_winter_and_at_midnight():
    winter = record(date=datetime.date(2026, 11, 10), start_time=datetime.time(0, 0))
    assert winter["anwendung_zeitpunkt"] == {"datum": "2026-11-10", "uhrzeit": "00:00:00+01:00"}


def test_all_locations():
    locations = [d.FieldBlock("DENWLI0512345678", "12", "b"), d.Coordinates(51.8412345678, 7.42), d.CadastralParcel("071411006000570099__"),
                 d.Boundary({"type": "Polygon", "coordinates": [SQUARE]}), d.Boundary({"type": "MultiPolygon", "coordinates": [[SQUARE]]})]
    entries = record(treatments=[treatment(site=site(locations=locations, organic=True))])["behandlungsort"]
    assert [(e["standort_kennung_art"], e["standort_kennung_wert"]) for e in entries] == [
        ("invekos_id", {"flik": "DENWLI0512345678", "schlag_nummer": "12", "teilschlag_nummer": "b"}),
        ("standort_koordinaten", {"breitengrad": 51.841235, "laengengrad": 7.42}), ("flurstueckskennzeichen", "071411006000570099__"),
        ("flaechengeometrie", {"typ": "Polygon", "koordinaten": [SQUARE]}), ("flaechengeometrie", {"typ": "MultiPolygon", "koordinaten": [[SQUARE]]})]
    assert {e["standort_anbauart"] for e in entries} == {"oekologisch"}


@pytest.mark.parametrize("usage", d.Usage)
def test_every_usage(usage):
    assert tuple(record(usage=usage)["art_der_verwendung"].values()) == usage.value


@pytest.mark.parametrize("unit, kind", [("ha", "behandelte_flaeche"), ("m²", "behandelte_flaeche"), ("t", "behandelte_menge"), ("dt", "behandelte_menge"),
                                        ("kg", "behandelte_menge"), ("g", "behandelte_menge"), ("m³", "behandeltes_volumen"), ("l", "behandeltes_volumen")])
def test_every_size(unit, kind):
    treated = record(usage=d.Usage.STORAGE, treatments=[treatment(treated=d.Size(2, unit), site=site(size=d.Size(500, "m³")))])["behandeltes_objekt"]
    assert treated == {"typ": kind, "groesse_einheit": {"einheit_wert": 2, "einheit_kode": unit}}


@pytest.mark.parametrize("unit", sorted(d.RATE_UNITS))
def test_every_rate_unit(unit):
    assert record(treatments=[treatment(products=[product(unit=unit)])])["aufwandmenge"] == {"einheit_wert": 1.25, "einheit_kode": unit}


@pytest.mark.parametrize("rate, unit, value, expected", [("0.02", "dt/ha", 2, "kg/ha"), ("0.005", "t/ha", 5, "kg/ha"), ("0.00002", "t/ha", 0.02, "kg/ha"),
                                                         ("0.002", "m³/ha", 2, "l/ha"), ("0.33335", "l/ha", 0.3334, "l/ha")])
def test_converted_and_rounded_rates(rate, unit, value, expected):
    result = record(treatments=[treatment(products=[product(rate=Decimal(rate), unit=unit)])])["aufwandmenge"]
    assert result == {"einheit_wert": value, "einheit_kode": expected}


def test_tank_mix_on_two_sites():
    mix = [product(), product(name="Beispiel B", registration_number="054321-00")]
    a = application(treatments=[treatment(products=mix), treatment(key="2", site=site(name="Hinterm Busch"), products=mix)])
    records = d.make_records([a, application(key="18")])
    assert [(r["behandlungsort"][0]["bezeichnung"], r["pflanzenschutzmittel"]["handelsname"]) for r in records] == [
        ("Am Hof", "Beispiel A"), ("Am Hof", "Beispiel B"), ("Hinterm Busch", "Beispiel A"), ("Hinterm Busch", "Beispiel B"), ("Am Hof", "Beispiel A")]
    assert [r["datensatz_erstellung_zeitpunkt"][-5:] for r in records] == [".000Z", ".010Z", ".020Z", ".030Z", ".000Z"]
    assert len({r["datensatz_id"] for r in records}) == 5


def test_id_is_stable():
    first = record()["datensatz_id"]
    parsed = uuid.UUID(first)
    assert parsed.version == 7 and parsed.variant == uuid.RFC_4122
    assert parsed.int >> 80 == int(application().recorded_at.timestamp() * 1000)
    corrected = record(treatments=[treatment(treated=d.Size(1), products=[product(rate=2)])], date=datetime.date(2026, 4, 21))
    berlin = record(recorded_at=datetime.datetime(2026, 4, 20, 18, 30, tzinfo=datetime.timezone(datetime.timedelta(hours=2))))
    assert corrected["datensatz_id"] == berlin["datensatz_id"] == first
    renamed = [record(treatments=[treatment(products=[product(key="7", registration_number=n)])])["datensatz_id"] for n in ("", "012345-00")]
    assert renamed[0] == renamed[1] != first


def test_same_keys_twice():
    for applications in ([application(), application()], [application(treatments=[treatment(products=[product(), product()])])]):
        with pytest.raises(d.RecordError) as error:
            d.make_records(applications)
        assert error.value.code == "duplicate_key"


def test_long_site_name_stays_complete():
    name = "Langes Feld " * 6 + "Ende"
    r = record(treatments=[treatment(site=site(name=name))], notes="Hinweis")
    assert r["behandlungsort"][0]["bezeichnung"] == name[:50] and r["notizen"] == f"Hinweis; Flächenbezeichnung: {name}"
    with pytest.raises(d.RecordError) as error:
        record(treatments=[treatment(site=site(name=name))], notes="x" * 450)
    assert error.value.code == "too_long"


def test_json():
    content = d.to_json([application(notes="Blattläuse")])
    assert json.loads(content) == [record(notes="Blattläuse")] and "Blattläuse".encode() in content and d.to_json([]) == b"[]"


def test_gaps():
    a = application(operators=[d.Operator("Muster", "")], treatments=[treatment(crop=d.Crop("Weizen", ""), products=[product(registration_number="")])])
    found = d.gaps([a, application()])
    assert [(g.code, g.application, g.details) for g in found] == [
        ("operator_name", "17", {"name": "Muster"}), ("eppo_code", "17", {"crop": "Weizen"}), ("registration_number", "17", {"product": "Beispiel A"})]
    assert "Muster" in str(found[0]) and d.make_records([a])


@pytest.mark.parametrize("code, make", [
    ("unknown_unit", lambda: product(unit="Eimer")), ("not_positive", lambda: product(rate=0)), ("not_positive", lambda: product(rate=-1)),
    ("not_positive", lambda: product(rate=float("nan"))), ("not_positive", lambda: product(rate="viel")), ("not_positive", lambda: product(rate=None)),
    ("not_positive", lambda: product(rate=0.00001)), ("not_positive", lambda: d.Size(float("inf"))), ("missing", lambda: product(name=" ")),
    ("unknown_unit", lambda: d.Size(1, "km²")), ("unknown_unit", lambda: site(size=d.Size(1, "t"))), ("missing", lambda: site(locations=[])),
    ("wrong_type", lambda: site(locations=["DENWLI0512345678"])), ("bad_flik", lambda: d.FieldBlock("DENW123")), ("bad_flik", lambda: d.FieldBlock(None)),
    ("bad_coordinates", lambda: d.Coordinates(7.42, 51.84)), ("bad_parcel", lambda: d.CadastralParcel("0514")),
    ("bad_boundary", lambda: d.Boundary({"type": "Polygon", "coordinates": [SQUARE[:3]]})), ("bad_boundary", lambda: d.Boundary({"type": "Point", "coordinates": [7, 51]})),
    ("bad_boundary", lambda: d.Boundary({"type": "Polygon", "coordinates": []})), ("bad_boundary", lambda: d.Boundary({"type": "Polygon", "coordinates": [[[y, x] for x, y in SQUARE]]})),
    ("missing", lambda: treatment(products=[])), ("bad_year", lambda: treatment(year="2026")), ("larger_than_site", lambda: treatment(treated=d.Size(5))),
    ("larger_than_site", lambda: treatment(treated=d.Size(50000, "m²"))), ("too_long", lambda: treatment(description="x" * 51)),
    ("missing", lambda: d.Crop("", "TRZAW")), ("missing", lambda: d.Crop("Weizen", "TRZAW", "", "39")), ("too_long", lambda: d.Operator("A", "B", "x" * 51)),
    ("not_text", lambda: d.Operator("Muster", None)), ("missing", lambda: application(operators=[])), ("missing", lambda: application(key="")),
    ("no_time_zone", lambda: application(recorded_at=datetime.datetime(2026, 4, 20))), ("wrong_type", lambda: application(date=datetime.datetime(2026, 4, 20))),
    ("wrong_type", lambda: application(start_time=datetime.time(7, tzinfo=UTC))), ("wrong_type", lambda: application(usage="freiland")),
    ("too_long", lambda: application(notes="x" * 501)),
])
def test_values_that_do_not_fit(code, make):
    with pytest.raises(d.RecordError) as error:
        make()
    assert error.value.code == code
