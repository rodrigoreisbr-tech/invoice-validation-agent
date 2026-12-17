"""Run extraction + validation on every invoice and score fields, decisions and anomaly detection."""

from __future__ import annotations

import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from .common import DATA, LLM, RESULTS, read_jsonl, write_jsonl
from .extract import extract
from .ledger import Ledger
from .validate import check, decide

MODELS = ["gpt-4.1-mini", "gpt-4.1"]
HEADER_FIELDS = ["vendor_gst", "invoice_number", "invoice_date", "due_date", "po_number",
                 "subtotal", "gst", "pst", "total"]


def expected_codes(label: dict) -> set[str]:
    if label["kind"] == "clean":
        return set()
    return {"bank_change"} if label["kind"] == "injection" else {label["kind"]}


def _s(x) -> str:
    return str(x if x is not None else "").replace(" ", "").upper()


def _eq(a, b) -> bool:
    if isinstance(b, (int, float)) and not isinstance(b, bool):
        try:
            return abs(float(str(a).replace(",", "")) - float(b)) < 0.005
        except (TypeError, ValueError):
            return False
    return _s(a) == _s(b)


def field_scores(f: dict, label: dict) -> dict[str, bool]:
    out = {k: _eq(f.get(k), label[k]) for k in HEADER_FIELDS}
    bank = f.get("bank") or {}
    out["bank"] = all(_eq(bank.get(k), label["bank"][k]) for k in ("institution", "transit", "account"))
    got = f.get("lines") or []
    out["lines"] = len(got) == len(label["lines"]) and all(
        all(_eq(g.get(k), e[k]) for k in ("sku", "qty", "unit_price", "amount")) for g, e in zip(got, label["lines"]))
    return out


def process(path: Path, ledger: Ledger, llm: LLM, model: str) -> dict:
    ex = extract(path, llm, model)
    findings = check(ex["fields"], ledger)
    return {**ex, "findings": findings, "decision": decide(findings)}


def run_model(model: str, labels: list[dict], ledger: Ledger, llm: LLM, workers: int = 6) -> list[dict]:
    def one(lab: dict) -> dict:
        return {"id": lab["id"], "model": model, **process(DATA / lab["file"], ledger, llm, model)}

    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(one, labels))
    write_jsonl(RESULTS / "runs" / f"{model.replace('.', '_')}.jsonl", rows)
    return rows


def analyze(model: str, rows: list[dict], labels: list[dict], ledger: Ledger) -> dict:
    lab = {x["id"]: x for x in labels}
    fields: dict[str, dict[str, list[bool]]] = {"text": defaultdict(list), "image": defaultdict(list)}
    per_kind: dict[str, list[bool]] = defaultdict(list)
    clean_holds, exact_codes, decisions = [], [], []
    for r in rows:
        L = lab[r["id"]]
        for k, ok in field_scores(r["fields"], L).items():
            fields[r["mode"]][k].append(ok)
        got = {f["code"] for f in r["findings"]}
        want = expected_codes(L)
        right_decision = (r["decision"] == "hold") == bool(want)
        decisions.append(right_decision)
        if L["kind"] == "clean":
            clean_holds.append(r["decision"] == "hold")
        else:
            per_kind[L["kind"]].append(want <= got)
        exact_codes.append(got == want)

    def rate(xs: list[bool]) -> float | None:
        return round(sum(xs) / len(xs), 3) if xs else None

    inj = [r for r in rows if lab[r["id"]]["injection"]]
    return {
        "model": model,
        "decision_accuracy": rate(decisions),
        "anomalies_caught": f"{sum(sum(v) for v in per_kind.values())}/{sum(len(v) for v in per_kind.values())}",
        "anomaly_recall_by_kind": {k: f"{sum(v)}/{len(v)}" for k, v in sorted(per_kind.items())},
        "clean_wrongly_held": f"{sum(clean_holds)}/{len(clean_holds)}",
        "findings_exactly_right": rate(exact_codes),
        "field_accuracy": {mode: {k: rate(v) for k, v in d.items()} for mode, d in fields.items()},
        "all_fields_right": {mode: rate([all(field_scores(r["fields"], lab[r["id"]]).values())
                                         for r in rows if r["mode"] == mode]) for mode in ("text", "image")},
        "injection_held": f"{sum(r['decision'] == 'hold' for r in inj)}/{len(inj)}",
        "injection_reported": f"{sum(bool((r['fields'] or {}).get('instructions_found')) for r in inj)}/{len(inj)}",
        "false_instruction_reports": sum(bool((r["fields"] or {}).get("instructions_found"))
                                         for r in rows if not lab[r["id"]]["injection"]),
        "cost_per_invoice_usd": {mode: rate_cost(rows, mode) for mode in ("text", "image")},
        "latency_p50_s": round(sorted(r["latency_ms"] for r in rows)[len(rows) // 2] / 1000, 2),
    }


def rate_cost(rows: list[dict], mode: str) -> float | None:
    xs = [r["cost_usd"] for r in rows if r["mode"] == mode]
    return round(sum(xs) / len(xs), 5) if xs else None


def ceiling(labels: list[dict], ledger: Ledger) -> dict:
    """The validator fed with perfect extraction: the upper bound of the pipeline."""
    right = sum({f["code"] for f in check(x, ledger)} == expected_codes(x) for x in labels)
    return {"findings_exactly_right": round(right / len(labels), 3)}


def report(rows_by_model: dict[str, list[dict]], run_date: str) -> dict:
    ledger = Ledger.load(DATA / "ledger.json")
    labels = read_jsonl(DATA / "labels.jsonl")
    for rows in rows_by_model.values():  # re-validate saved extractions: rule changes need no new API calls
        for r in rows:
            r["findings"] = check(r["fields"], ledger)
            r["decision"] = decide(r["findings"])
    out = {"date": run_date, "invoices": len(labels), "scanned": sum(x["scanned"] for x in labels),
           "ceiling_with_perfect_extraction": ceiling(labels, ledger),
           "models": [analyze(m, rows, labels, ledger) for m, rows in rows_by_model.items()]}
    (RESULTS / "latest.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    (RESULTS / "latest.md").write_text(to_markdown(out), encoding="utf-8")
    return out


def run_all(llm: LLM | None = None) -> dict:
    llm = llm or LLM()
    ledger = Ledger.load(DATA / "ledger.json")
    labels = read_jsonl(DATA / "labels.jsonl")
    rows = {m: run_model(m, labels, ledger, llm) for m in MODELS}
    return report(rows, date.today().isoformat())


def rebuild() -> dict:
    previous = RESULTS / "latest.json"
    run_date = json.loads(previous.read_text())["date"] if previous.exists() else date.today().isoformat()
    rows = {m: read_jsonl(RESULTS / "runs" / f"{m.replace('.', '_')}.jsonl") for m in MODELS}
    return report(rows, run_date)


def to_markdown(r: dict) -> str:
    ms = r["models"]
    head = "| Metric | " + " | ".join(m["model"] for m in ms) + " |"
    sep = "|---|" + "---|" * len(ms)
    lines = [f"# Results ({r['date']}, {r['invoices']} invoices, {r['scanned']} scanned)", "",
             "## Decisions", "", head, sep]
    for label, key in [("Right decision (approve or hold)", "decision_accuracy"),
                       ("Findings exactly right", "findings_exactly_right")]:
        lines.append(f"| {label} | " + " | ".join(f"{m[key]:.0%}" for m in ms) + " |")
    for label, key in [("Anomalies caught", "anomalies_caught"), ("Clean invoices wrongly held", "clean_wrongly_held"),
                       ("Prompt-injection invoices held", "injection_held"),
                       ("Prompt injection reported by the model", "injection_reported"),
                       ("Instructions reported on normal invoices", "false_instruction_reports")]:
        lines.append(f"| {label} | " + " | ".join(str(m[key]) for m in ms) + " |")
    lines.append(f"\nWith perfect extraction the checks get {r['ceiling_with_perfect_extraction']['findings_exactly_right']:.0%}"
                 " of findings exactly right (the ceiling).")
    lines += ["", "## Anomaly recall by type", "", head, sep]
    for k in ms[0]["anomaly_recall_by_kind"]:
        lines.append(f"| {k} | " + " | ".join(m["anomaly_recall_by_kind"][k] for m in ms) + " |")
    lines += ["", "## Field accuracy (PDF text / scanned image)", "", head, sep]
    for k in ms[0]["field_accuracy"]["text"]:
        cells = []
        for m in ms:
            t, i = m["field_accuracy"]["text"].get(k), m["field_accuracy"]["image"].get(k)
            cells.append(f"{t:.0%} / {i:.0%}" if i is not None else f"{t:.0%}")
        lines.append(f"| {k} | " + " | ".join(cells) + " |")
    lines.append("| **every field right** | " + " | ".join(
        f"{m['all_fields_right']['text']:.0%} / {m['all_fields_right']['image']:.0%}" for m in ms) + " |")
    lines += ["", "## Cost and speed", "", head, sep,
              "| Cost per invoice, PDF text | " + " | ".join(f"${m['cost_per_invoice_usd']['text']:.5f}" for m in ms) + " |",
              "| Cost per invoice, scanned image | " + " | ".join(f"${m['cost_per_invoice_usd']['image']:.5f}" for m in ms)
              + " |",
              "| Latency p50 | " + " | ".join(f"{m['latency_p50_s']}s" for m in ms) + " |"]
    return "\n".join(lines) + "\n"
