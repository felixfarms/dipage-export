# SPDX-FileCopyrightText: 2026 Felix Wierling
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Records in the data standard for plant protection applications of the Julius Kühn-Institut (JKI), version 1.0.0"""
import datetime
import hashlib
import json
import uuid
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from .models import NOTES, SHORT_TEXT, Boundary, CadastralParcel, Coordinates, FieldBlock, RecordError, positive
from .units import CONVERTED

FORMAT_VERSION = "1.0.0"
GERMANY = ZoneInfo("Europe/Berlin")
OBJECT_TYPES = {"area": "behandelte_flaeche", "amount": "behandelte_menge", "volume": "behandeltes_volumen"}
SIZE_TYPES = {"area": "flaeche", "volume": "volumen"}


@dataclass(frozen=True)
class Gap:
    """Required information that is missing; ``code`` stays the same across languages"""
    code: str
    text: str
    application: str                        # key of the application
    details: dict = field(default_factory=dict)

    def __str__(self):
        return self.text


def _record_id(application, treatment, product):
    """UUIDv7 that is the same in every export, so that DiPAgE recognises repeated and corrected records"""
    recorded = application.recorded_at.astimezone(datetime.UTC)
    source = "/".join((application.key, treatment.key, product.key or product.registration_number or product.name, recorded.isoformat()))
    value = int(recorded.timestamp() * 1000) << 80 | int.from_bytes(hashlib.sha256(source.encode()).digest()[:10], "big")
    value = value & ~(0xF << 76) | 0x7 << 76        # version 7
    value = value & ~(0x3 << 62) | 0x2 << 62        # variant of RFC 9562
    return str(uuid.UUID(int=value))


def _recorded_at(application, number):
    """Records of one application are 10 ms apart: this is how DiPAgE recognises a tank mix."""
    moment = application.recorded_at.astimezone(datetime.UTC) + datetime.timedelta(milliseconds=10 * number)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _size(size):
    return {"einheit_wert": positive(size.value, "size"), "einheit_kode": size.unit}


def _location(location):
    match location:
        case FieldBlock():
            value = {"flik": location.flik}
            if location.field_number:
                value["schlag_nummer"] = location.field_number
            if location.part_number:
                value["teilschlag_nummer"] = location.part_number
            return "invekos_id", value
        case Coordinates():
            return "standort_koordinaten", {"breitengrad": round(location.latitude, 6), "laengengrad": round(location.longitude, 6)}
        case CadastralParcel():
            return "flurstueckskennzeichen", location.identifier
        case Boundary():
            return "flaechengeometrie", {"typ": location.geometry["type"], "koordinaten": location.geometry["coordinates"]}


def _sites(site):
    entries = []
    for location in site.locations:
        kind, value = _location(location)
        entry = {"standort_kennung_art": kind, "standort_kennung_wert": value}
        if site.organic is not None:
            entry["standort_anbauart"] = "oekologisch" if site.organic else "konventionell"
        entry |= {"standort_groesse_art": SIZE_TYPES[site.size.kind], "standort_groesse_einheit": _size(site.size)}
        if site.name:
            entry["bezeichnung"] = site.name[:SHORT_TEXT]
        entries.append(entry)
    return entries


def _notes(application, treatment):
    """Site names may have 50 characters; a longer one is given in full in the notes."""
    notes = [application.notes] if application.notes else []
    if len(treatment.site.name) > SHORT_TEXT:
        notes.append(f"Flächenbezeichnung: {treatment.site.name}")
    text = "; ".join(notes)
    if len(text) > NOTES:
        raise RecordError(f"The notes with the full site name are longer than {NOTES} characters.", "too_long", field="notes", longest=NOTES)
    return text


def _record(application, treatment, product, number):
    unit, factor = CONVERTED.get(product.unit, (product.unit, 1))
    area, kind = application.usage.value
    record = {
        "datensatz_id": _record_id(application, treatment, product),
        "datensatz_erstellung_zeitpunkt": _recorded_at(application, number),
        "datensatz_format_version": FORMAT_VERSION,
        "anwender": [{"nachname": o.last_name, "vorname": o.first_name} | ({"zusatz": o.role} if o.role else {}) for o in application.operators],
        "pflanzenschutzmittel": {"handelsname": product.name},
        "aufwandmenge": {"einheit_wert": positive(product.rate, "rate", factor), "einheit_kode": unit},
        "anwendung_zeitpunkt": {"datum": application.date.isoformat()},
        "kulturart": {"name": treatment.crop.name, "eppo_code": treatment.crop.eppo_code},
        "jahr": str(treatment.year),
        "art_der_verwendung": {"bereich": area, "art": kind},
        "behandeltes_objekt": {"typ": OBJECT_TYPES[treatment.treated.kind], "groesse_einheit": _size(treatment.treated)},
        "behandlungsort": _sites(treatment.site),
    }
    if product.registration_number:
        record["pflanzenschutzmittel"]["zulassungsnummer"] = product.registration_number
    if application.start_time is not None:
        # The schema (format "time") requires the offset from UTC
        start = datetime.datetime.combine(application.date, application.start_time, GERMANY)
        record["anwendung_zeitpunkt"]["uhrzeit"] = start.isoformat(timespec="seconds").split("T")[1]
    if treatment.crop.bbch_from:
        record["kulturart"]["bbch"] = {"von": treatment.crop.bbch_from, "bis": treatment.crop.bbch_to or treatment.crop.bbch_from}
    if treatment.description:
        record["behandeltes_objekt"]["beschreibung"] = treatment.description
    if notes := _notes(application, treatment):
        record["notizen"] = notes
    return record


def make_records(applications):
    """One record per application, site and product, as dictionaries"""
    records, ids = [], set()
    for application in applications:
        pairs = [(treatment, product) for treatment in application.treatments for product in treatment.products]
        for number, (treatment, product) in enumerate(pairs):
            record = _record(application, treatment, product, number)
            if record["datensatz_id"] in ids:
                raise RecordError(f"The keys are not unique: application {application.key}, treatment {treatment.key}, product {product.name}.",
                                  "duplicate_key", application=application.key, treatment=treatment.key, product=product.name)
            ids.add(record["datensatz_id"])
            records.append(record)
    return records


def to_json(applications):
    """Content of a JSON file for DiPAgE"""
    return json.dumps(make_records(applications), ensure_ascii=False, indent=2, allow_nan=False).encode()


def gaps(applications):
    """Required information that is missing. The export works nevertheless, DiPAgE then asks for it."""
    found = []
    for application in applications:
        def add(code, text, **details):
            gap = Gap(code, text, application.key, details)
            if gap not in found:
                found.append(gap)
        for operator in application.operators:
            name = f"{operator.first_name} {operator.last_name}".strip()
            if not operator.first_name.strip() or not operator.last_name.strip():
                add("operator_name", f"First or last name of the operator is missing: {name or '?'}.", name=name)
        for treatment in application.treatments:
            if not treatment.crop.eppo_code.strip():
                add("eppo_code", f"The EPPO code is missing: {treatment.crop.name}.", crop=treatment.crop.name)
            for product in treatment.products:
                if not product.registration_number.strip():
                    add("registration_number", f"The registration number is missing: {product.name}.", product=product.name)
    return found
