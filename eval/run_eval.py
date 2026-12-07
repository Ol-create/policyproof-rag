"""Send every test question to the running server and write results.csv.

Usage: python eval/run_eval.py [--force]
Refuses to overwrite an existing results.csv (it holds your hand judgements) unless --force.
Full responses, with quotes, go to eval/responses.jsonl for judging.
"""
import csv
import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "test_questions.csv"
OUT = ROOT / "results.csv"
RAW = ROOT / "eval" / "responses.jsonl"
URL = "http://127.0.0.1:8000/ask"
ID_COL, Q_COL = "id", "question"  # match the headers in test_questions.csv
COLUMNS = ["id", "question", "answered", "answer", "citations", "outcome", "notes"]  # CONTRACT


def main() -> None:
    if OUT.exists() and "--force" not in sys.argv:
        sys.exit(f"{OUT.name} exists; rerun with --force to overwrite your judgements.")

    with QUESTIONS.open(newline="", encoding="utf-8-sig") as f:
        questions = list(csv.DictReader(f))

    rows, raw = [], []
    with httpx.Client(timeout=70) as client:
        for q in questions:
            start = time.perf_counter()
            try:
                r = client.post(URL, json={"question": q[Q_COL]})
                status, data = r.status_code, r.json()
            except httpx.HTTPError as e:
                status, data = None, {"error": str(e)}
            ms = round((time.perf_counter() - start) * 1000)
            raw.append({"id": q[ID_COL], "status": status, "ms": ms, "response": data})

            if status == 200:
                answered = "true" if data["answered"] else "false"
                answer = data["answer"]
                # one entry per doc_id#section, even if several quotes came from that section
                cites = ";".join(dict.fromkeys(f'{c["doc_id"]}#{c["section"]}' for c in data["citations"]))
            else:  # keep failures visible; never record them as refusals
                answered, answer, cites = "", f"ERROR {status}: {data.get('error')}", ""

            rows.append({"id": q[ID_COL], "question": q[Q_COL], "answered": answered,
                         "answer": answer, "citations": cites, "outcome": "", "notes": ""})
            print(f"{q[ID_COL]:>4}  {status}  answered={answered:<5}  {ms:>6} ms  {cites or '-'}")

    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    RAW.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in raw) + "\n", encoding="utf-8")
    print(f"Wrote {OUT} and {RAW}")


if __name__ == "__main__":
    main()
