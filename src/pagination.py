from typing import Annotated

from fastapi import Query
from pydantic import BaseModel

Offset = Annotated[int, Query(ge=0)]
Limit = Annotated[int, Query(ge=1, le=100)]


class Page[T](BaseModel):
    items: list[T]
    total: int
