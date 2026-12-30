from collections.abc import Sequence
from typing import Annotated, Generic, TypeVar

from fastapi import Depends, Query
from pydantic import BaseModel
from sqlalchemy import Row, Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

T = TypeVar("T")


class Page(BaseModel, Generic[T]):  # noqa: UP046
    items: list[T]
    total: int


class PageQuery:
    def __init__(
        self, limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0
    ) -> None:
        self.limit, self.offset = limit, offset


PageParams = Annotated[PageQuery, Depends()]


async def paginate[*Ts](
    session: AsyncSession, query: Select[*Ts], page: PageQuery
) -> tuple[Sequence[Row[*Ts]], int]:
    total = await session.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = (await session.execute(query.limit(page.limit).offset(page.offset))).all()
    return rows, total or 0
