"""Creates dipage_example.json: a tank mix of two products on two made-up fields. Import it in DiPAgE to try it out."""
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
