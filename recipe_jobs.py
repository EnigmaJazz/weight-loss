"""Recipe photos that the server reads in the background, one at a time.

The user continues in the app, so the result waits here. It is only in memory,
for RECIPE_KEEP_S, and each user can only reach their own."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Optional

import ai_client
from constants import RECIPE_KEEP_S, RECIPE_NOTICE_WAIT_S, get_logger
from models import CheckedRecipe, RecipeJob

logger = get_logger("recipe_jobs")

Read = Callable[[], Awaitable[Optional[CheckedRecipe]]]
Tell = Callable[[RecipeJob], Awaitable[None]]


class RecipeJobs:
    def __init__(self) -> None:
        self._jobs: dict[int, RecipeJob] = {}
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self._turn = asyncio.Lock()  # reading uses many processor cores

    def get(self, user_id: int) -> Optional[RecipeJob]:
        """The job of this user. This forgets the results that are too old."""
        now = time.monotonic()
        for owner, job in list(self._jobs.items()):
            if job.state != "reading" and now - job.ended >= RECIPE_KEEP_S:
                del self._jobs[owner]
        return self._jobs.get(user_id)

    def is_reading(self, user_id: int) -> bool:
        job = self.get(user_id)
        return job is not None and job.state == "reading"

    def start(self, user_id: int, job: RecipeJob, read: Read, tell: Tell) -> None:
        """Begin ``job`` in place of the last one of this user. ``tell`` runs
        if the app does not collect the result."""
        self.drop(user_id)
        self._jobs[user_id] = job
        self._tasks[user_id] = asyncio.create_task(self._run(job, read, tell))

    def drop(self, user_id: int, job_id: Optional[str] = None) -> bool:
        """Stop and forget the job of this user, or only the job ``job_id``."""
        job = self._jobs.get(user_id)
        if job is None or job_id not in (None, job.id):
            return False
        del self._jobs[user_id]
        task = self._tasks.pop(user_id, None)
        if task:
            task.cancel()
        return True

    async def close(self) -> None:
        """Stop all work, so that the temporary folders are deleted."""
        tasks = list(self._tasks.values())
        for user_id in list(self._jobs):
            self.drop(user_id)
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _run(self, job: RecipeJob, read: Read, tell: Tell) -> None:
        state = "failed"  # also after an error that nobody expected
        try:
            async with self._turn:
                job.recipe = await read()
            state = "ready" if job.recipe else "nothing"
        except (ai_client.ModelError, TimeoutError, ValueError) as exc:
            # The message of the other errors can hold text of the photo.
            reason = str(exc) if isinstance(exc, ai_client.ModelError) else type(exc).__name__
            logger.warning("a recipe photo could not be read: %s", reason)
        finally:
            job.state, job.ended = state, time.monotonic()
        await asyncio.sleep(RECIPE_NOTICE_WAIT_S)
        if not job.seen:
            await tell(job)
