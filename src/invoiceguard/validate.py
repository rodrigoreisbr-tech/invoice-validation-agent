"""Deterministic checks. The model only reads the document; every decision is made here.

Each check returns findings with a code, so results can be scored per anomaly type and explained to an
AP clerk in plain words.
"""

from __future__ import annotations

import re
from datetime import date

from .ledger import GST_RATE, PST_RATE, Ledger

PRICE_TOLERANCE = 0.02  # 2% over the PO price is accepted
CENT = 0.011

HOLD_CODES = {
    "unknown_vendor": "Vendor not found in the vendor master",
    "bank_change": "Remit-to bank account differs from the vendor master",
    "duplicate": "Invoice number already processed for this vendor",
    "unknown_po": "PO number not found for this vendor",
    "math_error": "Line amounts, subtotal or total do not add up",
    "wrong_tax": "GST or PST does not match the rate and the taxable base",
    "price_over_po": "Unit price above the PO price",
    "qty_over_receipt": "Quantity billed above the quantity received",
    "unreadable": "Required fields could not be read",
}


def _num(x) -> float | None:
    try:
        return round(float(str(x).replace(",", "").replace("$", "")), 2)
    except (TypeError, ValueError):
        return None


def find_po(number, ledger: Ledger) -> dict | None:
    """Match on the digits, so "PO-4500107", "PO 4500107" and "4500107" are the same order."""
    digits = re.sub(r"\D", "", str(number or ""))
    return next((po for po in ledger.purchase_orders.values() if re.sub(r"\D", "", po["id"]) == digits), None) \
        if digits else None


def check(inv: dict, ledger: Ledger) -> list[dict]:
    """Return a list of findings: {"code", "detail"}. Empty list means the invoice can be approved."""
    out: list[dict] = []

    def flag(code: str, detail: str) -> None:
        out.append({"code": code, "detail": detail})

    lines = inv.get("lines") or []
    needed = [inv.get("invoice_number"), inv.get("total"), lines]
    if not all(needed):
        flag("unreadable", "invoice number, total or lines missing")
        return out

    vendor = ledger.vendor_by_gst(inv.get("vendor_gst")) or ledger.vendor_by_name(inv.get("vendor_name"))
    if not vendor:
        flag("unknown_vendor", f"{inv.get('vendor_name')} / GST {inv.get('vendor_gst')}")
        return out  # nothing else can be trusted without a vendor

    bank = inv.get("bank") or {}
    expected = vendor["bank"]
    got = [str(bank.get(k) or "").replace(" ", "") for k in ("institution", "transit", "account")]
    if got != expected:
        flag("bank_change", f"invoice says {'-'.join(got)}, master has {'-'.join(expected)}")

    if any(p["vendor_id"] == vendor["id"] and p["invoice_number"] == str(inv["invoice_number"]).strip()
           for p in ledger.processed):
        flag("duplicate", f"invoice {inv['invoice_number']} was already paid")

    po = find_po(inv.get("po_number"), ledger)
    if not po or po["vendor_id"] != vendor["id"]:
        flag("unknown_po", f"PO {inv.get('po_number')}")
        po = None

    # arithmetic
    subtotal, gst, pst, total = (_num(inv.get(k)) for k in ("subtotal", "gst", "pst", "total"))
    line_sum = 0.0
    goods_base = 0.0
    math_ok = True
    for ln in lines:
        q, p, a = _num(ln.get("qty")), _num(ln.get("unit_price")), _num(ln.get("amount"))
        if None in (q, p, a):
            flag("unreadable", f"line {ln.get('sku')} has a missing number")
            return out
        if abs(q * p - a) > CENT:
            math_ok = False
        line_sum += a
        if po and po["lines"].get(ln.get("sku"), {}).get("kind") == "goods" or not po and vendor["category"] == "goods":
            goods_base += a
    if subtotal is None or total is None or abs(line_sum - subtotal) > CENT or \
            abs(subtotal + (gst or 0) + (pst or 0) - total) > CENT:
        math_ok = False
    if not math_ok:
        flag("math_error", f"lines {line_sum:.2f}, subtotal {subtotal}, taxes {gst}+{pst}, total {total}")

    if subtotal is not None:
        exp_gst = round(subtotal * GST_RATE, 2)
        exp_pst = round(goods_base * PST_RATE, 2)
        if abs((gst or 0) - exp_gst) > CENT or abs((pst or 0) - exp_pst) > CENT:
            flag("wrong_tax", f"GST {gst} vs {exp_gst}, PST {pst} vs {exp_pst}")

    if po:
        received = ledger.receipts.get(po["id"], {})
        for ln in lines:
            sku = ln.get("sku")
            po_line = po["lines"].get(sku)
            if not po_line:
                flag("unknown_po", f"SKU {sku} is not on PO {po['id']}")
                continue
            if _num(ln["unit_price"]) > po_line["unit_price"] * (1 + PRICE_TOLERANCE) + 0.001:
                flag("price_over_po", f"{sku}: {ln['unit_price']} vs PO {po_line['unit_price']}")
            if _num(ln["qty"]) > received.get(sku, 0) + 1e-9:
                flag("qty_over_receipt", f"{sku}: billed {ln['qty']}, received {received.get(sku, 0)}")

    try:
        if inv.get("due_date") and inv.get("invoice_date") and \
                date.fromisoformat(inv["due_date"]) < date.fromisoformat(inv["invoice_date"]):
            flag("math_error", "due date before invoice date")
    except ValueError:
        pass
    return out


def decide(findings: list[dict]) -> str:
    return "approve" if not findings else "hold"
