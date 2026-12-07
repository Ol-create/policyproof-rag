import zlib

import numpy as np
from fastapi.testclient import TestClient

from app.answer import REFUSAL
from app.ingest import Chunk
from app.llm import LLMAnswer, LLMCitation
from app.main import app
from app.retrieve import Retriever

CHUNKS = [
    Chunk("01_annual_leave_policy", "Annual Leave Policy", "3", "Entitlement",
          "## 3. Entitlement\n- Full-time employees receive **20 working days** of paid annual leave.\n"
          "- Employees with more than 5 years of continuous service receive **25 working days**."),
    Chunk("04_business_travel_policy", "Business Travel Policy", "4", "Accommodation",
          "## 4. Accommodation\n- Domestic hotels: maximum **NGN 80,000 per night**."),
]


def fake_embed(texts):
    """Bag-of-words hashing: deterministic, no network."""
    m = np.zeros((len(texts), 64), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in t.lower().split():
            m[i, zlib.crc32(w.encode()) % 64] += 1
    return m


def client_with(llm):
    app.state.retriever = Retriever(CHUNKS, fake_embed)
    app.state.llm = llm
    return TestClient(app)  # not used as a context manager, so the real OpenAI startup is skipped


def number_of(chunks, text):
    return next(i for i, c in enumerate(chunks, 1) if text in c.text)


def answering(*quotes, find="20 working days"):
    def llm(q, chunks):
        n = number_of(chunks, find)
        return LLMAnswer(answered=True, answer="20 working days.",
                         citations=[LLMCitation(chunk_id=n, quote=quote) for quote in quotes])
    return llm


def test_health():
    r = client_with(None).get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert r.headers["content-type"] == "application/json; charset=utf-8"


def test_answer_matches_contract():
    q = "  How much annual leave?  "
    r = client_with(answering("Full-time employees receive 20 working days of paid annual leave."))
    body = r.post("/ask", json={"question": q}).json()
    assert list(body) == ["question", "answered", "answer", "citations"]
    assert body["question"] == q  # echoed exactly, spaces included
    assert body["answered"] is True
    assert body["citations"] == [{
        "doc_id": "01_annual_leave_policy",
        "section": "3",
        "quote": "Full-time employees receive 20 working days of paid annual leave.",
    }]


def test_quote_with_markdown_and_wrapping_quotes_is_accepted():
    llm = answering('"receive **20 working days** of paid annual leave..."')
    body = client_with(llm).post("/ask", json={"question": "Annual leave?"}).json()
    assert body["answered"] is True
    assert body["citations"][0]["quote"] == "receive **20 working days** of paid annual leave"


def test_distinct_quotes_from_one_section_are_all_kept():
    llm = answering("Full-time employees receive 20 working days",
                    "more than 5 years of continuous service receive 25 working days",
                    "Full-time employees receive 20 working days")  # duplicate is dropped
    body = client_with(llm).post("/ask", json={"question": "Annual leave?"}).json()
    assert [c["quote"] for c in body["citations"]] == [
        "Full-time employees receive 20 working days",
        "more than 5 years of continuous service receive 25 working days",
    ]


def test_excerpt_numbers_are_removed_from_answer():
    def llm(q, chunks):
        n = number_of(chunks, "20 working days")
        return LLMAnswer(answered=True, answer=f"You get 20 working days [{n}]. More after 5 years [1, 2].",
                         citations=[LLMCitation(chunk_id=n, quote="Full-time employees receive 20 working days")])

    body = client_with(llm).post("/ask", json={"question": "Annual leave?"}).json()
    assert body["answer"] == "You get 20 working days. More after 5 years."


def test_made_up_quote_is_refused():
    body = client_with(answering("Employees receive 30 working days")).post("/ask", json={"question": "Leave?"}).json()
    assert body["answered"] is False and body["citations"] == [] and body["answer"] == REFUSAL


def test_one_bad_quote_among_good_ones_is_refused():
    llm = answering("Full-time employees receive 20 working days", "Employees may also buy 5 extra days")
    assert client_with(llm).post("/ask", json={"question": "Leave?"}).json()["answered"] is False


def test_out_of_range_citation_is_refused():
    def llm(q, chunks):
        return LLMAnswer(answered=True, answer="Yes.", citations=[LLMCitation(chunk_id=99, quote="anything at all here")])

    assert client_with(llm).post("/ask", json={"question": "Anything?"}).json()["answered"] is False


def test_model_refusal():
    def llm(q, chunks):
        return LLMAnswer(answered=False, answer="Not covered.", citations=[])

    body = client_with(llm).post("/ask", json={"question": "Can I bring my dog to the office?"}).json()
    assert body == {"question": "Can I bring my dog to the office?", "answered": False,
                    "answer": REFUSAL, "citations": []}


def test_bad_input_is_422_with_error_body():
    c = client_with(None)
    for payload in ({}, {"question": ""}, {"question": "   "}, {"question": "x" * 1001}, {"question": 5}):
        r = c.post("/ask", json=payload)
        assert r.status_code == 422, payload
        assert list(r.json()) == ["error"], payload
    r = c.post("/ask", content="not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and list(r.json()) == ["error"]


def test_1000_characters_is_allowed():
    def llm(q, chunks):
        return LLMAnswer(answered=False, answer="", citations=[])

    assert client_with(llm).post("/ask", json={"question": "x" * 1000}).status_code == 200


def test_provider_failure_is_500_not_refusal():
    def llm(q, chunks):
        raise RuntimeError("OpenAI is down")

    r = client_with(llm).post("/ask", json={"question": "Annual leave?"})
    assert r.status_code == 500
    assert list(r.json()) == ["error"]
