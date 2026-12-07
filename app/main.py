import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from openai import OpenAI

from app.answer import answer_question
from app.config import CHAT_MODEL, EMBED_MODEL, POLICY_DIR, TOP_K
from app.ingest import load_policies
from app.llm import make_llm
from app.retrieve import Retriever, make_embedder
from app.schemas import AskRequest, AskResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("policyproof")


@asynccontextmanager
async def lifespan(app: FastAPI):
    client = OpenAI(timeout=20, max_retries=1)
    chunks = load_policies(POLICY_DIR)
    app.state.retriever = Retriever(chunks, make_embedder(client, EMBED_MODEL))
    app.state.llm = make_llm(client, CHAT_MODEL)
    log.info("Indexed %d sections; chat=%s embed=%s k=%d", len(chunks), CHAT_MODEL, EMBED_MODEL, TOP_K)
    yield


app = FastAPI(title="PolicyProof", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    err = exc.errors()[0]
    field = ".".join(p for p in err.get("loc", ()) if isinstance(p, str) and p != "body")
    message = f"{field}: {err['msg']}" if field else err["msg"]
    return JSONResponse(status_code=422, content={"error": message})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest, request: Request):
    try:
        return answer_question(body.question, request.app.state.retriever, request.app.state.llm, TOP_K)
    except Exception:
        log.exception("Failed to answer: %s", body.question)
        return JSONResponse(status_code=500, content={"error": "Internal error while answering"})
