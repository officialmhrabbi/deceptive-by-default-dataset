"""
Inter-rater reliability between the first author's codes and a second HUMAN coder.

Run from this folder once the second coder has filled in second_coder_sheet.csv:

    python -X utf8 second_coder_kappa.py                      (uses ../second_coder_sheet.csv)
    python -X utf8 second_coder_kappa.py path/to/sheet.csv

A screen counts as double-coded when all seven category cells hold 0 or 1.
Screens left completely blank are skipped, so a subset can be coded.
A row with some cells filled and some blank stops the script.
"""
import csv, sys

CATS = [("Sneaking", "sneaking"), ("Urgency", "urgency"), ("Misdirection", "misdirection"),
        ("Social proof", "social_proof"), ("Scarcity", "scarcity"), ("Obstruction", "obstruction"),
        ("Forced action", "forced_action")]

def kappa(a, b):
    n = len(a); po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return po, (None if pe == 1 else (po - pe) / (1 - pe))

def fmt(k):
    return "undefined (no variation)" if k is None else f"{k:.2f}"

path = sys.argv[1] if len(sys.argv) > 1 else "../second_coder_sheet.csv"
first = {r["screen_id"]: r for r in csv.DictReader(open("coded_dataset.csv", encoding="utf-8-sig"))}
sheet = list(csv.DictReader(open(path, encoding="utf-8-sig")))

coded, partial = [], []
for r in sheet:
    cells = [(r.get(c) or "").strip() for c, _ in CATS]
    if all(v == "" for v in cells):
        continue
    if any(v not in ("0", "1") for v in cells):
        partial.append(r["screen_id"])
    else:
        coded.append(r)
if partial:
    sys.exit(f"These rows are partly filled or hold values other than 0/1: {partial}. Fix them and rerun.")
if not coded:
    sys.exit("No screen has been coded yet: every category cell in the sheet is blank.")
unknown = [r["screen_id"] for r in coded if r["screen_id"] not in first]
if unknown:
    sys.exit(f"Screen ids not in coded_dataset.csv: {unknown}")

ids = [r["screen_id"] for r in coded]
second = {r["screen_id"]: r for r in coded}
n = len(ids)
print(f"Double-coded screens: {n} of {len(first)}")
alla, allb, dis = [], [], []
per = {}
for col, key in CATS:
    a = [int(first[s][key]) for s in ids]; b = [int(second[s][col]) for s in ids]
    po, k = kappa(a, b); per[key] = k; alla += a; allb += b
    print(f"  {col:14s} first {sum(a):2d}  second {sum(b):2d}  agreement {100*po:5.1f}%  kappa {fmt(k)}")
    dis += [(s, col, x, y) for s, x, y in zip(ids, a, b) if x != y]
po, k_all = kappa(alla, allb)
agree = sum(x == y for x, y in zip(alla, allb))
anya = [int(any(int(first[s][key]) for _, key in CATS)) for s in ids]
anyb = [int(any(int(second[s][col]) for col, _ in CATS)) for s in ids]
po_any, k_any = kappa(anya, anyb)
print(f"All {len(alla)} category decisions: {agree} agree ({100*po:.1f}%), kappa {fmt(k_all)}")
print(f"Any-pattern: {sum(x == y for x, y in zip(anya, anyb))} of {n} screens agree ({100*po_any:.1f}%), kappa {fmt(k_any)}")
print(f"Second coder: {sum(anyb)} of {n} screens with at least one pattern")
if dis:
    print(f"\nDisagreements to resolve by discussion ({len(dis)}):")
    for s, col, x, y in dis:
        print(f"  {s:10s} {col:14s} first={x} second={y}")
