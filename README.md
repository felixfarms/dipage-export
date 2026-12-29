# dipage-export

**English:** Python package that turns plant protection records into a JSON file for [DiPAgE](https://dipage.julius-kuehn.de/de), the German web app for spray records. It uses the data standard of the Julius Kühn-Institut (JKI), version 1.0.0. It has no user interface and can be built into your own software.

**Deutsch:** Python-Paket, das Pflanzenschutz-Aufzeichnungen als JSON-Datei für [DiPAgE](https://dipage.julius-kuehn.de/de) ausgibt, im Datenstandard des Julius Kühn-Instituts (JKI), Version 1.0.0. Es hat keine Oberfläche und lässt sich in eigene Programme einbauen, zum Beispiel in eine Ackerschlagkartei.

- **One record per application, field and product**, as the data standard requires
- **Tank mixes stay together:** DiPAgE recognises them by the time stamps
- **No duplicates:** the record IDs stay the same in every export, so DiPAgE recognises records that it already has, including corrected ones
- **Strict input:** units, sizes and locations that the standard does not allow are rejected with a clear message
- **`gaps`** lists missing required information, e.g. a first name or an EPPO code

This is a building block for people who write software, not a ready-made program. It was created on an arable farm for its own farm management software.

**Privacy:** The package works offline and sends nothing. The file contains names, locations and spray records, so treat it accordingly.

## Disclaimer

The software comes without any warranty and is not connected to the JKI. You remain responsible for complete and correct records. The package checks the format, not whether an application was permitted.

## Installation

Python 3.11 or later and Git:

```
pip install git+https://github.com/felixfarms/dipage-export
```

In your own software, better pin a version, e.g. with `@v0.1.0` at the end of the address. On Windows, `tzdata` (time zones) is installed as well; there are no other dependencies.

## Example

This is [`examples/tank_mix.py`](examples/tank_mix.py), a tank mix of two products on two fields:

```python
import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import dipage_export as dipage

berlin = ZoneInfo("Europe/Berlin")
wheat = dipage.Crop("Winterweichweizen", "TRZAW", bbch_from="37", bbch_to="39")
mix = [
    dipage.Product("Beispielmittel A", "012345-00", 1.25, "l/ha"),
    dipage.Product("Beispielmittel B", "054321-00", 0.3, "kg/ha"),
]
home = dipage.Site("Am Hof", dipage.Size(4.25), [dipage.FieldBlock("DENWLI0512345678", "12", "b"), dipage.Coordinates(51.84, 7.42)])
forest = dipage.Site("Hinterm Busch", dipage.Size(2), [dipage.Coordinates(51.85, 7.43)])

application = dipage.Application(
    key="2026-17",                              # e.g. the primary key in your database
    recorded_at=datetime.datetime(2026, 4, 20, 18, 30, tzinfo=berlin),
    date=datetime.date(2026, 4, 20),
    start_time=datetime.time(7, 45),
    operators=[dipage.Operator("Muster", "Erika", role="Betriebsleiterin")],
    treatments=[
        dipage.Treatment("field-1", home, treated=dipage.Size(3.5), crop=wheat, year=2026, products=mix),
        dipage.Treatment("field-2", forest, treated=dipage.Size(2), crop=wheat, year=2026, products=mix),
    ],
    notes="Indikation: Septoria-Blattdürre",
)

for gap in dipage.gaps([application]):
    print("Missing:", gap)
Path("dipage_example.json").write_bytes(dipage.to_json([application]))
print("dipage_example.json with", len(dipage.make_records([application])), "records")
```

The file contains four records. In DiPAgE, load it with the import function.

All fields are described in [`models.py`](src/dipage_export/models.py).

| Field in the standard | Comes from |
|---|---|
| `datensatz_id` | `recorded_at` and the keys |
| `datensatz_erstellung_zeitpunkt` | `Application.recorded_at` |
| `anwender` | `Application.operators` |
| `pflanzenschutzmittel`, `aufwandmenge` | `Product` |
| `anwendung_zeitpunkt` | `Application.date`, `Application.start_time` |
| `kulturart` | `Crop` |
| `jahr` | `Treatment.year` |
| `art_der_verwendung` | `Application.usage` |
| `behandeltes_objekt` | `Treatment.treated`, `Treatment.description` |
| `behandlungsort` | `Site` |
| `notizen` | `Application.notes` |

## Good to know

- **Keep the keys and `recorded_at`** when you correct a record. They make up the ID; with new values, DiPAgE sees a new record. The primary keys of your database are a good choice. If a product has no `key`, its registration number is used, or its name if there is none.
- **`recorded_at`** is the time of entry, not of the application. The law sets a time limit for the entry, so do not use the time of the export.
- **Site and treated size:** `Site.size` is the whole field, `treated` the part that was treated.
- **Several locations** of a site describe the same place in different ways. If there is an area application, the FLIK comes first.
- **Year:** for arable crops the harvest year. An application in autumn 2025 in winter wheat belongs to 2026.
- **Start time** is local time in Germany. The file contains it with the offset from UTC, because the schema requires that.
- **Units:** `RATE_UNITS` lists the units of the standard. `dt/ha`, `t/ha` and `m³/ha` are not among them and are converted. Numbers are rounded to 4 decimals.
- **Long site names:** the standard allows 50 characters. If a name is longer, the full name is also written to the notes.
- **Missing information:** without a first name, EPPO code or registration number, the file is created nevertheless. Show the result of `gaps` to your users. The registration number may only be missing for emergency authorisations. Whether a start time or growth stage (BBCH) is required depends on the product, so `gaps` does not check it.

Values that do not fit raise `RecordError`. Its text is English; `error.code` and `error.details` stay the same across languages, so your software can show its own text. The same applies to the entries of `gaps`.

## Limits

- Not included: railway tracks (`gleise`), forest (`forst`) and roads (`wege`) as locations, and the CSV and XML formats of the standard.
- The package only writes files, it does not read them.
- Locations outside Germany are rejected.

## Data standard

"PSM-Anwendungsdatensatz" 1.0.0 of the Julius Kühn-Institut: [schema and documents](https://dipage.julius-kuehn.de/de/downloads), [field reference](https://dipage.julius-kuehn.de/de/record-reference) (German). The schema names no licence and is therefore not part of this package. The list of units comes from the [BVL](https://psm-api.bvl.bund.de/).

## Tests

```
pip install ".[test]"
pytest
```

The tests use made-up data and need no network access. To check every record against the official schema as well, download it from the page above and set the environment variable `DIPAGE_SCHEMA` to the path of the file.

## Contributing

Bugs and suggestions are welcome as issues, changes as pull requests with a test. Issues in German are fine, too. Contributions are under the same licence.

## Licence

Copyright © 2026 Felix Wierling. `AGPL-3.0-or-later`, see [LICENSE](LICENSE). Use and sale are allowed; anyone who passes the package on, or offers a modified version over a network, must make the source code available to the users.
