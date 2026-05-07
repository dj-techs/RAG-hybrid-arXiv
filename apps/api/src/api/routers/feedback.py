"""POST /feedback — store 👍/👎 + comment for a query."""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from api.deps import CurrentTenantDep, DbSession
from api.errors import NotFoundError
from ragcore.db.models import Feedback, Query

router = APIRouter(prefix="/feedback", tags=["feedback"])


class FeedbackRequest(BaseModel):
    query_id: uuid.UUID
    rating: int = Field(ge=-1, le=1)
    comment: str | None = Field(default=None, max_length=2000)


@router.post("", status_code=201)
async def submit_feedback(
    body: FeedbackRequest, session: DbSession, tenant: CurrentTenantDep
) -> dict[str, str]:
    # Make sure the query belongs to the tenant.
    q = (
        await session.execute(
            select(Query.id).where(Query.id == body.query_id, Query.tenant_id == tenant.id)
        )
    ).scalar_one_or_none()
    if q is None:
        raise NotFoundError("Query not found")

    stmt = (
        insert(Feedback)
        .values(query_id=body.query_id, rating=body.rating, comment=body.comment)
        .on_conflict_do_update(
            index_elements=[Feedback.query_id],
            set_={"rating": body.rating, "comment": body.comment},
        )
    )
    await session.execute(stmt)
    await session.commit()
    return {"status": "ok"}
