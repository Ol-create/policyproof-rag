"""Run questions N times through the real pipeline (no server) and tally outcomes.

Usage: python eval/stability.py <runs> <ids comma-separated|all> [variant_prompt_file]
Example: python eval/stability.py 5 all
"""
import csv
import sys
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from openai import OpenAI

import app.llm as llm_mod
from app.answer import answer_question
from app.config import CHAT_MODEL, EMBED_MODEL, POLICY_DIR, TOP_K
from app.ingest import load_policies
from app.retrieve import Retriever, make_embedder

runs, ids = int(sys.argv[1]), sys.argv[2]
if len(sys.argv) > 3:
    llm_mod.SYSTEM = open(sys.argv[3], encoding="utf-8").read()
    print("VARIANT PROMPT:", sys.argv[3])

client = OpenAI(timeout=60, max_retries=2)
retriever = Retriever(load_policies(POLICY_DIR), make_embedder(client, EMBED_MODEL))
llm = llm_mod.make_llm(client, CHAT_MODEL)

with open(Path(__file__).resolve().parent.parent / "test_questions.csv", newline="", encoding="utf-8") as f:
    qs = [r for r in csv.DictReader(f) if ids == "all" or r["id"] in ids.split(",")]


def one(q):
    r = answer_question(q["question"], retriever, llm, TOP_K)
    cites = ";".join(dict.fromkeys(f"{c.doc_id}#{c.section}" for c in r.citations))
    return q["id"], f"answered={r.answered} cites={cites or '-'}", r.answer


jobs = [q for q in qs for _ in range(runs)]
with ThreadPoolExecutor(8) as ex:
    results = list(ex.map(one, jobs))

tally = {}
for qid, sig, ans in results:
    tally.setdefault(qid, Counter())[sig] += 1
for qid in dict.fromkeys(q["id"] for q in qs):
    print(f"[{qid}]")
    for sig, n in tally[qid].most_common():
        print(f"   {n}/{runs}  {sig}")
if ids != "all":
    for qid, sig, ans in results:
        print(f"   ({qid}) {ans}")
