# PolicyProof

A retrieval-augmented (RAG) assistant that answers employee questions about Kestrel Nova Ltd's company policies. Every answer cites the policy section it came from, with a quote that is checked word for word against the source. If the policies don't contain the answer, it says so instead of guessing.

It runs as a small REST service: `GET /health` and `POST /ask`, following [API_CONTRACT.md](API_CONTRACT.md).

## Setup and running

Requires Python 3.11+ and an OpenAI API key with billing enabled.

```powershell
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env
```

Open `.env` and set `OPENAI_API_KEY=` to your key. Then start the service:

```powershell
python -m app
```

It listens on `http://127.0.0.1:8000`. Startup takes a few seconds while the policy sections are embedded. To use another port, set `PORT` in `.env`.

### Example

In PowerShell:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/ask -ContentType 'application/json' -Body '{"question": "How much paternity leave do I get?"}' | ConvertTo-Json -Depth 5
```

On macOS/Linux:

```bash
curl -s -X POST http://127.0.0.1:8000/ask -H "Content-Type: application/json" -d '{"question": "How much paternity leave do I get?"}'
```

Response:

```json
{
  "question": "How much paternity leave do I get?",
  "answered": true,
  "answer": "Fathers and partners receive 10 working days of paternity leave at full pay. It must be taken within 3 months of the child’s birth or adoption and may be taken in up to two blocks.",
  "citations": [
    {
      "doc_id": "08_parental_leave_policy",
      "section": "2",
      "quote": "Fathers and partners receive **10 working days** of paternity leave at full pay. It must be taken within **3 months** of the child's birth or adoption and may be taken in up to two blocks."
    }
  ]
}
```

A question the policies don't cover:

```json
{
  "question": "Can I bring my dog to the office?",
  "answered": false,
  "answer": "The policy documents do not contain information about this.",
  "citations": []
}
```

Invalid input (missing, empty or over 1000 characters) returns 422 `{"error": "..."}`. A failure inside the service, such as the model provider being unavailable, returns 500 `{"error": "..."}`, never a refusal.

### Testing with Postman

Start the service first (`python -m app`) and keep that terminal open. Use the Postman desktop app: the web version can't reach `127.0.0.1` without Postman's Desktop Agent.

1. **Health check:** create a request, set the method to **GET** and the URL to `http://127.0.0.1:8000/health`, and click **Send**. Expect `200 OK` with `{"status": "ok"}`.
2. **Ask a question:** create a request, set the method to **POST** and the URL to `http://127.0.0.1:8000/ask`. On the **Body** tab choose **raw**, then **JSON** from the dropdown (this sets `Content-Type: application/json`), paste a body, and click **Send**:

   ```json
   { "question": "How much paternity leave do I get?" }
   ```

Bodies to try:

| Body | Expected |
|---|---|
| `{ "question": "What is the deadline for submitting an expense claim?" }` | 200, answered, cites `05_expense_reimbursement_policy#2` |
| `{ "question": "I stayed in a hotel costing NGN 70,000 per night on a domestic work trip. Is that within the limit, and who needs to approve my claim?" }` | 200, answered, cites `04_business_travel_policy#4` and `05_expense_reimbursement_policy#3` |
| `{ "question": "Can I bring my dog to the office?" }` | 200, `answered: false`, `citations: []` |
| `{ "question": "" }` | 422, `{"error": "question: String should have at least 1 character"}` |
| `{}` | 422, `{"error": "question: Field required"}` |
| `{ "question": 42 }` | 422, `{"error": "question: Input should be a valid string"}` |

Optional automatic checks: on the POST request, open **Scripts → Post-response** (called **Tests** in older Postman versions), paste the script below, and send. Results appear in the response panel's **Test Results** tab. Save the requests in a collection and click **Run** to send them all at once.

```javascript
pm.test("status is 200", () => pm.response.to.have.status(200));

const body = pm.response.json();
pm.test("contract fields, in order", () =>
  pm.expect(Object.keys(body)).to.eql(["question", "answered", "answer", "citations"]));

pm.test("citations match answered", () => {
  if (body.answered) {
    pm.expect(body.citations.length).to.be.above(0);
    body.citations.forEach(c => pm.expect(c).to.have.all.keys("doc_id", "section", "quote"));
  } else {
    pm.expect(body.citations).to.eql([]);
  }
});
```

If Postman says **Could not send request** or `ECONNREFUSED`, the service isn't running. If a normal question returns 422, check that the body type is **raw → JSON**.

### Tests and evaluation

```powershell
python -m pytest -q                 # 14 offline tests; no API key or network needed
python eval/run_eval.py             # with the service running: runs the 15 test questions, writes results.csv
python eval/summarise.py            # counts the judged outcomes in results.csv
python eval/stability.py 5 all      # repeats every question 5 times to measure consistency (needs a key)
```

## Models

| Role | Model | Why |
|---|---|---|
| Answering | `gpt-6-luna` | Small, fast and cheap, and supports structured outputs, so the answer comes back as a typed object rather than free text to parse. Answers took 1.9–3.0 s in the final run. |
| Embeddings | `text-embedding-3-small` | Cheap and accurate enough for 48 short sections: every section needed to answer the test questions was in the top 8 results (see Retrieval below). |

Both can be changed in `.env` (`OPENAI_MODEL`, `OPENAI_EMBED_MODEL`).

## How it works

```
question ─► embed ─► top 8 sections by cosine similarity ─► model answers from those 8 only
        ─► code checks every quote against the cited section ─► answer, or refusal
```

| File | Role |
|---|---|
| `app/ingest.py` | Splits each policy into one chunk per numbered `## N.` section |
| `app/retrieve.py` | Embeds the chunks once at startup; in-memory cosine search with NumPy |
| `app/llm.py` | Prompt and the OpenAI structured-output call |
| `app/answer.py` | Runs retrieval and generation, verifies quotes, decides answer or refusal |
| `app/main.py` | FastAPI app: `/health`, `/ask`, error handling |

## Design choices

**How documents are split.** One chunk per numbered top-level section (`## 4. Accommodation`), giving 48 chunks from 10 documents, each 12–68 words. The contract cites `doc_id#section`, so a section is exactly the unit a citation names. Sections are also short and self-contained: one section holds one rule. Fixed-size chunks would cut rules in half and could span two sections, making the citation ambiguous. `###` subsections stay inside their parent section. The text before section 1 (a disclaimer and the policy number/version line) is skipped, because it has no section number to cite and holds no rules. Each chunk is embedded with its document title prepended, so a short section such as "2. Approval" keeps its context.

**Vector store.** A NumPy array in memory. 48 vectors embed in one API call at startup and search takes microseconds; a vector database would add setup with no benefit at this size.

**How many chunks are retrieved: 8.** Measured on the 15 test questions before any answering was built:

- Every section needed for the 12 answerable questions was in the top 8: 10 of 12 at rank 1, and the lowest needed section ranked 4th.
- Questions 11 and 12 each need two policies; both sections were retrieved for both (ranks 1 and 4, and 1 and 2).

With 48 short sections, 8 chunks is under 600 words of context, so a larger k costs little, and the margin protects against questions phrased differently from these 15.

**How refusal works.** The model decides, from the retrieved text, whether the question is answered, and code backs that decision:

1. The prompt tells the model to answer only from the numbered excerpts, and to set `answered=false` if they don't settle the question, including questions on a related topic they don't actually answer.
2. If the model answers, it must cite excerpts by number with a word-for-word quote. Code maps the number to the `doc_id` and section, so the model cannot invent a document, and checks each quote against that section using the contract's rule (ignore `**`, `#`, `-` and extra spaces).
3. If any quote fails the check, the model is asked once more (only if the first attempt left time inside the 60-second limit). If it still fails, the service refuses rather than return an answer it can't support.

A similarity threshold alone wasn't used. On these questions, the three unanswerable ones scored 0.31–0.34 against their best match and every answerable one scored 0.49 or higher, so a cut-off would have worked here, but the gap is narrow and depends on wording: "Can I bring my dog to the office?" still matched the hybrid-working section at 0.34. Whether text answers a question is a reading task, not a distance.

**Errors are not refusals.** If the model provider fails, the error propagates and the API returns 500. The contract forbids answering 200 with `answered: false` in that case, because it would look like a correct refusal.

**Staying under 60 seconds.** OpenAI calls time out after 20 s with one retry, and the quote-check retry only runs if the first attempt finished within 25 s.

## Known limitations

- **The quote check proves a quote exists, not that it supports the answer.** A real quote paired with a wrong conclusion would pass. Every answer in `results.csv` was checked by hand for this.
- **Small evaluation set.** 15 questions, so one question is about 7 percentage points. The test set was also used during development (see below), so the score is not from unseen questions.
- **Answers can vary between runs.** The model isn't deterministic. Question 11 failed once in 18 runs (see Results).
- **Policy text only.** Tables, images or attachments in policies would need extra handling. Text before a policy's first numbered section is not searchable.

## Results

### Changes made during evaluation

The same 15 questions were used to develop and to report, so these changes were tuned on the test set:

| Change | Why |
|---|---|
| Keep every distinct quote, not one per section | An early answer to Q1 stated three facts from one section; keeping one quote per section would have left facts uncited, against the contract |
| One `doc_id#section` per entry in `results.csv` | The column repeated a section when several quotes came from it |
| Strip excerpt numbers such as `[2]` from answers | Q4's answer ended with `[2]`, the model's internal reference to an excerpt |

No prompt changes were made after the first full evaluation run. One change came after the final run: responses now declare `Content-Type: application/json; charset=utf-8`, because Windows PowerShell 5.1 otherwise shows `child’s` as `childâ€™s`. It changes only the header, not any answer, so the results below still apply.

### Consistency

All 15 questions were run 5 times each through the real pipeline (`eval/stability.py`). Every question gave the same `answered` value and cited the same sections in all 5 runs. Question 11 was run 18 times in total and failed once: the model gave the hotel limit correctly but said the excerpts didn't say who approves the claim, although the expense approvals section was retrieved (rank 4). The likely cause is the travel policy's §6, which says costs *not* booked by the Travel Desk are claimed under the expense policy, which the model once read as excluding hotels. No prompt change was made for it: at about 1 failure in 18, a fix couldn't be told apart from chance in the time available. Details: [eval/stability_results.md](eval/stability_results.md).

### Final run

From the frozen code, judged by hand against the policy text. Full results: [results.csv](results.csv); responses with quotes: [eval/responses.jsonl](eval/responses.jsonl).

| Outcome | Count |
|---|---|
| correct | 12 |
| partially_correct | 0 |
| incorrect | 0 |
| correct_refusal | 3 |
| wrong_refusal | 0 |
| missed_refusal | 0 |

- **Correct answers:** 12
- **Correct refusals:** 3
- **Failures:** 0 in the final run (1 intermittent failure on question 11 across 18 development runs, described above)
