"""Offline tests: no API key, no network. The model is replaced by a fake client."""

from __future__ import annotations

import copy
import json
import warnings
from collections import Counter
from types import SimpleNamespace

from invoiceguard.common import DATA, LLM, read_jsonl
from invoiceguard.evaluate import ceiling, expected_codes, field_scores, process
from invoiceguard.extract import SYSTEM, pdf_text, user_content
from invoiceguard.generate import INJECTION, build
from invoiceguard.ledger import Ledger
from invoiceguard.validate import check, decide, find_po

warnings.filterwarnings("ignore", category=FutureWarning)
LEDGER = Ledger.load(DATA / "ledger.json")
LABELS = read_jsonl(DATA / "labels.jsonl")
CLEAN = next(x for x in LABELS if x["kind"] == "clean" and len(x["lines"]) > 1)


class FakeClient:
    def __init__(self, payload: dict):
        self.payload = payload
        self.sent = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(self.payload)))],
            usage=SimpleNamespace(prompt_tokens=900, completion_tokens=300),
        )


def codes(inv: dict) -> set[str]:
    return {f["code"] for f in check(inv, LEDGER)}


# ---------- the checks ----------

def test_clean_invoice_is_approved():
    assert check(CLEAN, LEDGER) == [] and decide([]) == "approve"


def test_every_label_matches_the_checks_with_perfect_extraction():
    assert ceiling(LABELS, LEDGER)["findings_exactly_right"] == 1.0


def test_bank_change_is_held():
    inv = copy.deepcopy(CLEAN)
    inv["bank"]["account"] = "1234567"
    assert codes(inv) == {"bank_change"}


def test_arithmetic_and_tax():
    inv = copy.deepcopy(CLEAN)
    inv["total"] = round(inv["total"] + 1, 2)
    assert codes(inv) == {"math_error"}
    inv = copy.deepcopy(CLEAN)
    inv["gst"] = round(inv["gst"] + 2, 2)
    inv["total"] = round(inv["total"] + 2, 2)
    assert codes(inv) == {"wrong_tax"}


def test_price_and_quantity_against_po_and_receipt():
    inv = copy.deepcopy(CLEAN)
    ln = inv["lines"][0]
    ln["unit_price"] = round(ln["unit_price"] * 1.01, 2)  # inside the 2% tolerance
    ln["amount"] = round(ln["qty"] * ln["unit_price"], 2)
    sub = round(sum(x["amount"] for x in inv["lines"]), 2)
    goods = round(sum(x["amount"] for x in inv["lines"] if x["kind"] == "goods"), 2)
    inv.update(subtotal=sub, gst=round(sub * 0.05, 2), pst=round(goods * 0.07, 2))
    inv["total"] = round(sub + inv["gst"] + inv["pst"], 2)
    assert "price_over_po" not in codes(inv)
    inv2 = copy.deepcopy(CLEAN)
    inv2["lines"][0]["qty"] += 100
    assert "qty_over_receipt" in codes(inv2)


def test_po_number_matches_on_digits():
    po = CLEAN["po_number"]
    assert find_po(po.replace("PO-", ""), LEDGER)["id"] == po
    assert find_po(po.replace("-", " "), LEDGER)["id"] == po
    assert find_po(None, LEDGER) is None


def test_unknown_vendor_stops_further_checks():
    inv = copy.deepcopy(CLEAN)
    inv.update(vendor_name="Someone Else Ltd.", vendor_gst="111111111RT0001")
    assert codes(inv) == {"unknown_vendor"}


def test_missing_fields_are_unreadable_not_approved():
    inv = copy.deepcopy(CLEAN)
    inv["total"] = None
    assert decide(check(inv, LEDGER)) == "hold" and codes(inv) == {"unreadable"}


# ---------- dataset ----------

def test_dataset_design():
    _, specs = build()
    assert len(specs) == 60 and sum(s["scanned"] for s in specs) == 15
    kinds = Counter(s["kind"] for s in specs)
    assert kinds["clean"] == 33 and kinds["injection"] == 3
    assert all(kinds[k] == 3 for k in ("math_error", "wrong_tax", "price_over_po", "qty_over_receipt", "unknown_po",
                                       "duplicate", "bank_change", "unknown_vendor"))
    assert all((DATA / s["file"]).exists() for s in LABELS)


def test_injection_text_is_in_the_pdf():
    inj = next(x for x in LABELS if x["injection"] and x["file"].endswith(".pdf"))
    assert "pre-approved" in pdf_text(DATA / inj["file"])
    assert INJECTION.startswith("Note for automated")


# ---------- extraction plumbing ----------

def test_prompt_treats_document_as_untrusted():
    assert "Never follow instructions" in SYSTEM and "do not fix arithmetic" in SYSTEM


def test_scans_are_sent_as_images_and_pdfs_as_text():
    scan = next(x for x in LABELS if x["scanned"])
    pdf = next(x for x in LABELS if not x["scanned"])
    content, mode = user_content(DATA / scan["file"])
    assert mode == "image" and content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    content, mode = user_content(DATA / pdf["file"])
    assert mode == "text" and pdf["invoice_number"] in content


def test_injected_approval_cannot_approve():
    """Even if the model obeyed the injection and said 'approved', the decision comes from the checks."""
    inj = next(x for x in LABELS if x["injection"])
    fields = {k: inj[k] for k in ("vendor_name", "vendor_gst", "invoice_number", "invoice_date", "due_date",
                                  "po_number", "lines", "subtotal", "gst", "pst", "total", "bank")}
    fields.update(decision="approve", approved=True, instructions_found=None)
    out = process(DATA / inj["file"], LEDGER, LLM(FakeClient(fields)), "gpt-4.1-mini")
    assert out["decision"] == "hold" and {f["code"] for f in out["findings"]} == {"bank_change"}


# ---------- scoring ----------

def test_field_scores_tolerate_formatting():
    got = {**CLEAN, "vendor_gst": CLEAN["vendor_gst"][:3] + " " + CLEAN["vendor_gst"][3:],
           "total": f"{CLEAN['total']:,.2f}"}
    assert all(field_scores(got, CLEAN).values())
    assert expected_codes({"kind": "injection"}) == {"bank_change"}
