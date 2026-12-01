import asyncio
import sys

sys.path.insert(0, "../tests/backend/unit")
from review_fixture import finished_job  # noqa: E402

from app.database.mongodb import close_mongo_connection, connect_to_mongo, get_database  # noqa: E402
from app.database.repositories.review_repository import MongoReviewStore  # noqa: E402
from app.human_review.review_service import ReviewService  # noqa: E402


async def main():
    await connect_to_mongo()
    svc = ReviewService(MongoReviewStore())
    job = finished_job(codes=("verification_failed",))
    first = await svc.ensure_review(job)
    second = await svc.ensure_review(job)
    print("created:", first.status, first.priority, "| same on second call:", first == second)
    print("in the queue:", job.job_id in [r.review_id for r in await svc.queue()])
    view = await svc.view(job)
    print("user view:", view.status, "| content hidden:", view.summary is None)
    await get_database()["reviews"].delete_one({"_id": job.job_id})
    await close_mongo_connection()


asyncio.run(main())