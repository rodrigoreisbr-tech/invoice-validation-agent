"""Reference data the accounts-payable team already trusts: vendor master, purchase orders, goods receipts
and the invoices processed before. Everything is fictional.

The buyer is Fieldstone Energy, in British Columbia: invoices carry GST (5%) on everything and PST (7%) on
goods only. Services are PST-exempt.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

GST_RATE = 0.05
PST_RATE = 0.07

# id, name, GST number, bank (institution, transit, account), category
VENDORS = [
    ("V01", "Coastline Electrical Supply Ltd.", "814522907RT0001", ("004", "08210", "5520193"), "goods"),
    ("V02", "Peak Safety Products Inc.", "783301456RT0001", ("001", "00450", "1188274"), "goods"),
    ("V03", "Fraser Metering Services", "829145003RT0001", ("003", "01990", "4401827"), "services"),
    ("V04", "Northshore Cable & Conduit", "771208834RT0001", ("010", "00120", "9038112"), "goods"),
    ("V05", "Bluepeak Engineering Consultants", "865530219RT0001", ("002", "40012", "7712045"), "services"),
    ("V06", "Interior Solar Mounting Co.", "802377645RT0001", ("004", "33115", "6630918"), "goods"),
    ("V07", "Granville Office Supplies", "790014532RT0001", ("001", "02280", "3349025"), "goods"),
    ("V08", "Westcoast Crane & Rigging", "848812290RT0001", ("003", "05510", "2208761"), "services"),
    ("V09", "Summit EV Hardware Ltd.", "856607431RT0001", ("010", "00775", "8125530"), "goods"),
    ("V10", "Delta Fleet Maintenance", "819933210RT0001", ("002", "10660", "5097314"), "services"),
]

# SKU catalogue per vendor: sku, description, unit price, kind ("goods" or "service")
CATALOGUE = {
    "V01": [("CE-1020", "Breaker 20A 2-pole", 64.50, "goods"), ("CE-3300", "Current transformer 300A", 118.00, "goods"),
            ("CE-0510", "Panel enclosure NEMA 4", 412.00, "goods"), ("CE-7781", "Copper wire 12 AWG, 75 m", 96.75, "goods")],
    "V02": [("PS-200", "Arc-flash face shield", 89.90, "goods"), ("PS-410", "Insulated gloves class 0", 54.25, "goods"),
            ("PS-905", "Lockout kit", 139.00, "goods")],
    "V03": [("FM-CAL", "Meter calibration, per meter", 145.00, "service"),
            ("FM-INS", "Submeter installation, per point", 280.00, "service")],
    "V04": [("NC-25", "Conduit EMT 1 in, 3 m", 18.40, "goods"), ("NC-90", "Armoured cable 6/3, per m", 12.85, "goods"),
            ("NC-44", "Junction box 8x8", 41.20, "goods")],
    "V05": [("BE-HR", "Electrical engineer, hourly", 165.00, "service"),
            ("BE-STAMP", "Drawing review and stamp", 950.00, "service")],
    "V06": [("SM-RAIL", "Racking rail 4.2 m", 72.00, "goods"), ("SM-CLAMP", "Mid clamp, box of 50", 210.00, "goods"),
            ("SM-FOOT", "Roof attachment foot", 23.60, "goods")],
    "V07": [("GO-PAPER", "Copy paper, case", 48.99, "goods"), ("GO-TONER", "Toner cartridge", 132.50, "goods")],
    "V08": [("WC-DAY", "Crane day rate with operator", 2450.00, "service"),
            ("WC-MOB", "Mobilization", 600.00, "service")],
    "V09": [("EV-L2", "Level 2 charger 48A", 1890.00, "goods"), ("EV-PED", "Charger pedestal", 640.00, "goods"),
            ("EV-CBL", "Replacement cable 7.5 m", 385.00, "goods")],
    "V10": [("DF-PM", "Preventive maintenance, per vehicle", 320.00, "service"),
            ("DF-HR", "Mechanic, hourly", 118.00, "service")],
}


@dataclass
class Ledger:
    vendors: dict[str, dict] = field(default_factory=dict)
    purchase_orders: dict[str, dict] = field(default_factory=dict)
    receipts: dict[str, dict] = field(default_factory=dict)  # po -> {sku: qty received}
    processed: list[dict] = field(default_factory=list)  # earlier invoices: vendor_id, invoice_number, total

    @classmethod
    def load(cls, path: Path) -> Ledger:
        return cls(**json.loads(path.read_text(encoding="utf-8")))

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.__dict__, indent=1, ensure_ascii=False), encoding="utf-8")

    def vendor_by_gst(self, gst: str | None) -> dict | None:
        key = (gst or "").replace(" ", "").upper()
        return next((v for v in self.vendors.values() if v["gst"] == key), None)

    def vendor_by_name(self, name: str | None) -> dict | None:
        n = (name or "").lower().replace(".", "").replace(",", "").strip()
        return next((v for v in self.vendors.values()
                     if v["name"].lower().replace(".", "").replace(",", "") == n), None)
