# SPDX-FileCopyrightText: 2026 Felix Wierling
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the application hands over. Values that the data standard cannot hold raise RecordError at once."""
import datetime
import math
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import Enum

from .units import CONVERTED, RATE_UNITS

SHORT_TEXT, NOTES = 50, 500                 # longest texts in the standard


class RecordError(ValueError):
    """Value that does not fit the data standard; ``code`` and ``details`` allow applications to translate the text"""

    def __init__(self, text, code, **details):
        super().__init__(text)
        self.code, self.details = code, details


def _text(value, field, longest=None, required=False):
    if not isinstance(value, str):
        raise RecordError(f"{field} must be a text.", "not_text", field=field)
    if required and not value.strip():
        raise RecordError(f"{field} is missing.", "missing", field=field)
    if longest and len(value) > longest:
        raise RecordError(f"{field} is longer than {longest} characters.", "too_long", field=field, longest=longest)


def _items(value, field, kind):
    """Tuple with at least one entry of this kind"""
    value = tuple(value)
    if not value:
        raise RecordError(f"{field} is missing.", "missing", field=field)
    if not all(isinstance(item, kind) for item in value):
        names = " or ".join(k.__name__ for k in getattr(kind, "__args__", (kind,)))
        raise RecordError(f"{field} may only contain {names}.", "wrong_type", field=field)
    return value


def positive(value, field, factor=1):
    """Rounded to 4 decimals, as float for JSON"""
    try:
        number = float((Decimal(str(value)) * factor).quantize(Decimal("0.0001"), ROUND_HALF_UP))
    except InvalidOperation:
        number = math.nan
    if not (math.isfinite(number) and number > 0):
        raise RecordError(f"{field} must be a number above 0 (at least 0.0001).", "not_positive", field=field, value=value)
    return number


class Usage(Enum):
    """"Art der Verwendung": area and kind"""
    FARMLAND = "freiland", "kulturland"
    NON_CROP_LAND = "freiland", "nicht_kulturland"
    PUBLIC_AREA = "freiland", "flaechen_allgemeinheit"
    STORAGE = "raum", "lager"
    GREENHOUSE = "raum", "gewaechshaus"
    INDOORS = "raum", "innenraum"
    SEED_TREATMENT = "beizung", "beizung_saatgut"
    PLANTING_MATERIAL = "beizung", "beizung_pflanzgut"


@dataclass(frozen=True)
class Operator:
    """Person who applied the product; the law requires both names, see ``gaps``"""
    last_name: str
    first_name: str
    role: str = ""

    def __post_init__(self):
        _text(self.last_name, "last_name")
        _text(self.first_name, "first_name")
        _text(self.role, "role", SHORT_TEXT)


@dataclass(frozen=True)
class Size:
    """Area (ha, m²), amount (g, kg, dt, t) or volume (l, m³)"""
    value: Decimal | float | int
    unit: str = "ha"

    KINDS = {"ha": "area", "m²": "area", "g": "amount", "kg": "amount", "dt": "amount", "t": "amount", "l": "volume", "m³": "volume"}

    def __post_init__(self):
        if self.unit not in self.KINDS:
            raise RecordError(f"The size cannot be given in {self.unit}.", "unknown_unit", field="size", unit=self.unit)
        positive(self.value, "size")

    @property
    def kind(self):
        return self.KINDS[self.unit]


@dataclass(frozen=True)
class FieldBlock:
    """FLIK from the area application, with the number of the field ("Schlag") and its part ("Teilschlag")"""
    flik: str
    field_number: str = ""
    part_number: str = ""

    def __post_init__(self):
        if not re.fullmatch(r"DE[A-Z]{2}[A-Z0-9]{12}", self.flik if isinstance(self.flik, str) else ""):
            raise RecordError(f"{self.flik!r} is not a FLIK (16 characters, starting with DE).", "bad_flik", value=self.flik)
        _text(self.field_number, "field_number")
        _text(self.part_number, "part_number")


@dataclass(frozen=True)
class Coordinates:
    """Point in WGS84, decimal degrees"""
    latitude: float
    longitude: float

    def __post_init__(self):
        # Germany with some margin; also catches swapped values
        if not (45 <= self.latitude <= 57 and 4 <= self.longitude <= 17):
            raise RecordError("The coordinates are not in Germany (latitude first, WGS84).", "bad_coordinates",
                              latitude=self.latitude, longitude=self.longitude)


@dataclass(frozen=True)
class CadastralParcel:
    """"Flurstückskennzeichen" with 20 characters, empty places as underscores"""
    identifier: str

    def __post_init__(self):
        if not re.fullmatch(r"[0-9_]{20}", self.identifier if isinstance(self.identifier, str) else ""):
            raise RecordError(f"{self.identifier!r} is not a cadastral identifier with 20 characters.", "bad_parcel", value=self.identifier)


@dataclass(frozen=True)
class Boundary:
    """Boundary as GeoJSON geometry (Polygon or MultiPolygon, WGS84, longitude first)"""
    geometry: dict

    def __post_init__(self):
        try:
            polygons = {"Polygon": lambda c: [c], "MultiPolygon": lambda c: c}[self.geometry["type"]](self.geometry["coordinates"])
            rings = [ring for polygon in polygons for ring in polygon]
            valid = bool(rings) and all(len(polygon) for polygon in polygons) and all(
                len(ring) >= 4 and tuple(ring[0]) == tuple(ring[-1]) and all(4 <= x <= 17 and 45 <= y <= 57 for x, y in ring) for ring in rings)
        except (KeyError, TypeError, ValueError, IndexError):
            valid = False
        if not valid:
            raise RecordError("The boundary is not a closed polygon in Germany (GeoJSON, WGS84, longitude first).", "bad_boundary")


@dataclass(frozen=True)
class Site:
    """The whole field, greenhouse or store, also if only a part of it was treated.

    ``locations`` describe the same place in different ways, for example FLIK and coordinates.
    """
    name: str
    size: Size
    locations: tuple[FieldBlock | Coordinates | CadastralParcel | Boundary, ...]
    organic: bool | None = None

    def __post_init__(self):
        _text(self.name, "site name")
        object.__setattr__(self, "locations", _items(self.locations, "locations", FieldBlock | Coordinates | CadastralParcel | Boundary))
        if self.size.kind == "amount":
            raise RecordError("The size of a site is an area or a volume.", "unknown_unit", field="site size", unit=self.size.unit)


@dataclass(frozen=True)
class Crop:
    """Name and EPPO code as in the BVL database; growth stages (BBCH) if relevant for the use"""
    name: str
    eppo_code: str
    bbch_from: str = ""
    bbch_to: str = ""                       # empty: same as bbch_from

    def __post_init__(self):
        _text(self.name, "crop name", required=True)
        _text(self.eppo_code, "eppo_code")
        _text(self.bbch_from, "bbch_from")
        _text(self.bbch_to, "bbch_to")
        if self.bbch_to and not self.bbch_from:
            raise RecordError("bbch_from is missing.", "missing", field="bbch_from")


@dataclass(frozen=True)
class Product:
    """Product with its rate per treated unit. ``key`` identifies it within the treatment, see ``Application``."""
    name: str
    registration_number: str                # empty only for emergency authorisations
    rate: Decimal | float | int
    unit: str
    key: str = ""

    def __post_init__(self):
        _text(self.name, "product name", required=True)
        _text(self.registration_number, "registration_number")
        _text(self.key, "key")
        if self.unit not in RATE_UNITS and self.unit not in CONVERTED:
            raise RecordError(f"The data standard does not have the unit {self.unit}.", "unknown_unit", field="rate", unit=self.unit)
        positive(self.rate, "rate", CONVERTED.get(self.unit, ("", 1))[1])


@dataclass(frozen=True)
class Treatment:
    """What was done on one site"""
    key: str
    site: Site
    treated: Size
    crop: Crop
    year: int                               # harvest year; outside of agriculture the year of the application
    products: tuple[Product, ...]
    description: str = ""                   # of the treated part

    def __post_init__(self):
        _text(self.key, "key", required=True)
        _text(self.description, "description", SHORT_TEXT)
        object.__setattr__(self, "products", _items(self.products, "products", Product))
        if not isinstance(self.year, int) or not 2000 <= self.year <= 2100:
            raise RecordError(f"{self.year!r} is not a year.", "bad_year", value=self.year)
        if self.treated.kind == self.site.size.kind == "area":
            hectares = [positive(size.value, "size") / (1 if size.unit == "ha" else 10000) for size in (self.treated, self.site.size)]
            if hectares[0] > hectares[1] * 1.0001 + 0.0001:
                raise RecordError("The treated area is larger than the site.", "larger_than_site", site=self.site.name)


@dataclass(frozen=True)
class Application:
    """One application on one or more sites, on one day.

    The record IDs are derived from ``recorded_at`` and the keys of application, treatment and product. Keep them when
    you correct something, for example by using the primary keys of your database: DiPAgE then recognises the record.
    """
    key: str
    recorded_at: datetime.datetime          # when it was entered, with time zone
    date: datetime.date
    operators: tuple[Operator, ...]
    treatments: tuple[Treatment, ...]
    start_time: datetime.time | None = None     # local time in Germany
    usage: Usage = Usage.FARMLAND
    notes: str = ""

    def __post_init__(self):
        _text(self.key, "key", required=True)
        _text(self.notes, "notes", NOTES)
        object.__setattr__(self, "operators", _items(self.operators, "operators", Operator))
        object.__setattr__(self, "treatments", _items(self.treatments, "treatments", Treatment))
        if not isinstance(self.recorded_at, datetime.datetime) or self.recorded_at.utcoffset() is None:
            raise RecordError("recorded_at needs a date, time and time zone.", "no_time_zone", field="recorded_at")
        if not isinstance(self.date, datetime.date) or isinstance(self.date, datetime.datetime):
            raise RecordError("date must be a date without time.", "wrong_type", field="date")
        if self.start_time is not None and self.start_time.tzinfo is not None:
            raise RecordError("start_time is local time without time zone.", "wrong_type", field="start_time")
        if not isinstance(self.usage, Usage):
            raise RecordError("usage must be a value of Usage.", "wrong_type", field="usage")
