from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Topic = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class ResearchRequest(BaseModel):
    topic: Topic
    session_id: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9_-]*$")
    output_format: Literal["text", "pdf", "json"] = "text"


class BatchEvalRequest(BaseModel):
    topics: list[Topic] = Field(default_factory=list, max_length=10)
