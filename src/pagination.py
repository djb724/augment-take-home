from typing import Annotated

from fastapi import Query
from pydantic import BaseModel

# Postgres OFFSET is a bigint; anything larger fails in the database instead of returning an empty page.
Offset = Annotated[int, Query(ge=0, le=2**63 - 1)]
Limit = Annotated[int, Query(ge=1, le=100)]


class Page[T](BaseModel):
    items: list[T]
    total: int
