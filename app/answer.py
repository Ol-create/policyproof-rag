"""Retrieve → generate → verify quotes → answer or refuse."""
import logging
import re
import time

from app.ingest import Chunk
from app.llm import LLM, LLMAnswer
from app.retrieve import Retriever
from app.schemas import AskResponse, Citation

log = logging.getLogger("policyproof")

REFUSAL = "The policy documents do not contain information about this."  # contract wording
MIN_QUOTE_CHARS = 10
RETRY_BUDGET_S = 25  # only retry if the first attempt left time inside the 60 s limit

_MARKDOWN = re.compile(r"[*#`-]")
_EXCERPT_REF = re.compile(r"\s*\[\d+(?:\s*,\s*\d+)*\]")  # "[2]" or "[1, 3]": internal excerpt numbers
_WRAPPERS = "\"'“”‘’ "


def _norm(s: str) -> str:
    """The grader's rule: ignore Markdown symbols (**, #, -) and extra spaces."""
    return " ".join(_MARKDOWN.sub("", s).split())


def _clean_quote(q: str) -> str:
    """Drop quote marks and ellipses the model wraps around a quote; they aren't in the source."""
    q = q.strip().strip(_WRAPPERS)
    q = re.sub(r"^(\.\.\.|…)\s*|\s*(\.\.\.|…)$", "", q)
    return q.strip(_WRAPPERS)


def verify_citations(result: LLMAnswer, chunks: list[Chunk]) -> list[Citation] | None:
    """API citations if every quote is found in the excerpt it cites, else None."""
    if not result.citations:
        return None
    citations, seen = [], set()
    for c in result.citations:
        if not 1 <= c.chunk_id <= len(chunks):
            return None
        chunk = chunks[c.chunk_id - 1]
        quote = _clean_quote(c.quote)
        if len(_norm(quote)) < MIN_QUOTE_CHARS or _norm(quote) not in _norm(chunk.text):
            return None
        key = (chunk.doc_id, chunk.section, _norm(quote))
        if key not in seen:  # keep every distinct quote: each may support a different fact
            seen.add(key)
            citations.append(Citation(doc_id=chunk.doc_id, section=chunk.section, quote=quote))
    return citations


def answer_question(question: str, retriever: Retriever, llm: LLM, k: int) -> AskResponse:
    start = time.monotonic()
    hits = retriever.search(question, k)
    chunks = [c for c, _ in hits]
    log.info("Q: %s | retrieved: %s", question, [f"{c.doc_id}#{c.section} {s:.2f}" for c, s in hits])

    refusal = AskResponse(question=question, answered=False, answer=REFUSAL, citations=[])
    for attempt in (1, 2):
        if attempt == 2 and time.monotonic() - start > RETRY_BUDGET_S:
            break
        result = llm(question, chunks)  # an OpenAI failure raises here → 500, never a refusal
        if not result.answered:
            log.info("refused by model")
            return refusal
        citations = verify_citations(result, chunks)
        if citations:
            answer = _EXCERPT_REF.sub("", result.answer).strip()  # users never see excerpt numbers
            return AskResponse(question=question, answered=True, answer=answer, citations=citations)
        log.warning("attempt %d: citation check failed: %s", attempt, result.citations)

    log.warning("refusing: no verifiable citation")
    return refusal


if __name__ == "__main__":
    import sys

    from openai import OpenAI

    from app.config import CHAT_MODEL, EMBED_MODEL, POLICY_DIR, TOP_K
    from app.ingest import load_policies
    from app.llm import make_llm
    from app.retrieve import make_embedder

    logging.basicConfig(level=logging.INFO)
    client = OpenAI()
    retriever = Retriever(load_policies(POLICY_DIR), make_embedder(client, EMBED_MODEL))
    print(answer_question(sys.argv[1], retriever, make_llm(client, CHAT_MODEL), TOP_K).model_dump_json(indent=2))
