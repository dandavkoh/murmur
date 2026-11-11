"""GET /directory/search: AD name lookup for speaker assignment and sharing."""

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app import auth
from app.deps import CurrentUser
from app.errors import error_responses

router = APIRouter(prefix="/directory", tags=["directory"])


class DirectoryHit(BaseModel):
    username: str = Field(description="AD account name, e.g. for `POST /meetings/{id}/shares`")
    name: str
    email: str | None


@router.get(
    "/search",
    summary="Search the company directory (max. 10 hits)",
    response_model=list[DirectoryHit],
    responses=error_responses(401, 503),
)
def search(q: Annotated[str, Query(min_length=2, max_length=64)], _user: CurrentUser):
    return [
        DirectoryHit(username=e.username, name=e.name, email=e.email)
        for e in auth.search_directory(q)
    ]
