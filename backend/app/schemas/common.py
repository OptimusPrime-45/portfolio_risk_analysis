"""Shared Pydantic building blocks: ORM base, pagination, envelopes.

Money is ``Decimal`` end to end (docs/architecture.md 4.8). Pydantic v2
serialises ``Decimal`` to a JSON *string*, which is exactly what we want: the
frontend parses it with a decimal-safe helper instead of losing paise to an
IEEE-754 double.
"""
from __future__ import annotations

from typing import Annotated, Generic, TypeVar

from fastapi import Depends, Query
from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class APIModel(BaseModel):
    """Base for request/response bodies built by hand."""

    model_config = ConfigDict(populate_by_name=True)


class ORMModel(BaseModel):
    """Base for responses read straight off a SQLAlchemy row."""

    model_config = ConfigDict(from_attributes=True, use_enum_values=True)


class MessageResponse(APIModel):
    message: str


class Page(BaseModel, Generic[T]):
    """Uniform pagination envelope for ``/holdings`` and ``/insights``."""

    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int

    @classmethod
    def build(cls, items: list[T], total: int, page: int, page_size: int) -> "Page[T]":
        pages = (total + page_size - 1) // page_size if page_size else 0
        return cls(items=items, total=total, page=page, page_size=page_size, pages=pages)


class Pagination(BaseModel):
    """Query-param dependency; ``offset`` keeps the repositories dumb."""

    page: int = Field(1, ge=1)
    page_size: int = Field(50, ge=1, le=500)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


def pagination_params(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=500)] = 50,
) -> Pagination:
    return Pagination(page=page, page_size=page_size)


PageParams = Annotated[Pagination, Depends(pagination_params)]
