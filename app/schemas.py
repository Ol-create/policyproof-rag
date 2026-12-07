from pydantic import BaseModel, Field, field_validator


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)  # contract: 1–1000 characters

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("question must not be empty")
        return v  # unchanged: the response must echo the question exactly as received


class Citation(BaseModel):
    doc_id: str
    section: str
    quote: str


class AskResponse(BaseModel):
    question: str
    answered: bool
    answer: str
    citations: list[Citation]
