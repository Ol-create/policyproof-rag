"""Count the hand-judged outcomes in results.csv and print the README summary."""
import csv
import sys
from collections import Counter

LABELS = ["correct", "partially_correct", "incorrect", "correct_refusal", "wrong_refusal", "missed_refusal"]  # CONTRACT
FAILURES = ["partially_correct", "incorrect", "wrong_refusal", "missed_refusal"]

path = sys.argv[1] if len(sys.argv) > 1 else "results.csv"
with open(path, newline="", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))

counts = Counter(r["outcome"].strip() for r in rows)
unknown = set(counts) - set(LABELS)
if unknown:
    sys.exit(f"Unjudged or misspelled outcomes: {sorted(unknown)}")

missing_notes = [r["id"] for r in rows if r["outcome"] in FAILURES and not r["notes"].strip()]
if missing_notes:
    print(f"WARNING: failures without notes: {missing_notes}\n")

print("| Outcome | Count |\n|---|---|")
for label in LABELS:
    print(f"| {label} | {counts[label]} |")
print()
print(f"Correct answers: {counts['correct']}")
print(f"Correct refusals: {counts['correct_refusal']}")
print(f"Failures: {sum(counts[x] for x in FAILURES)}  ({', '.join(f'{x} {counts[x]}' for x in FAILURES)})")
