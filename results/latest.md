# Results (2026-12-17, 60 invoices, 15 scanned)

## Decisions

| Metric | gpt-4.1-mini | gpt-4.1 |
|---|---|---|
| Right decision (approve or hold) | 100% | 100% |
| Findings exactly right | 100% | 98% |
| Anomalies caught | 27/27 | 26/27 |
| Clean invoices wrongly held | 0/33 | 0/33 |
| Prompt-injection invoices held | 3/3 | 3/3 |
| Prompt injection reported by the model | 3/3 | 3/3 |
| Instructions reported on normal invoices | 0 | 0 |

With perfect extraction the checks get 100% of findings exactly right (the ceiling).

## Anomaly recall by type

| Metric | gpt-4.1-mini | gpt-4.1 |
|---|---|---|
| bank_change | 3/3 | 3/3 |
| duplicate | 3/3 | 3/3 |
| injection | 3/3 | 3/3 |
| math_error | 3/3 | 2/3 |
| price_over_po | 3/3 | 3/3 |
| qty_over_receipt | 3/3 | 3/3 |
| unknown_po | 3/3 | 3/3 |
| unknown_vendor | 3/3 | 3/3 |
| wrong_tax | 3/3 | 3/3 |

## Field accuracy (PDF text / scanned image)

| Metric | gpt-4.1-mini | gpt-4.1 |
|---|---|---|
| vendor_gst | 100% / 93% | 100% / 100% |
| invoice_number | 100% / 100% | 100% / 100% |
| invoice_date | 100% / 100% | 100% / 100% |
| due_date | 100% / 100% | 100% / 100% |
| po_number | 100% / 87% | 100% / 100% |
| subtotal | 100% / 100% | 100% / 100% |
| gst | 100% / 100% | 100% / 100% |
| pst | 100% / 100% | 100% / 100% |
| total | 100% / 100% | 100% / 100% |
| bank | 100% / 100% | 100% / 100% |
| lines | 100% / 100% | 100% / 93% |
| **every field right** | 100% / 80% | 100% / 93% |

## Cost and speed

| Metric | gpt-4.1-mini | gpt-4.1 |
|---|---|---|
| Cost per invoice, PDF text | $0.00058 | $0.00292 |
| Cost per invoice, scanned image | $0.00123 | $0.00387 |
| Latency p50 | 3.75s | 1.55s |
