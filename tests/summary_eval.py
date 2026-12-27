"""Check the weekly summary (R5) against the real model. pytest does not run it.

    .venv/bin/python -m tests.summary_eval http://127.0.0.1:18600/v1

Run it after a change of the model or of weekly_summary.py. The weeks are
invented. Target: at least 18 of the 20 weeks get a text in two attempts. Read
the texts too: the code cannot judge the tone.
"""

import asyncio
import sys
from datetime import date, timedelta

import ai_client
import weekly_summary
from constants import SUMMARY_ATTEMPTS, SUMMARY_TIMEOUT_S, get_logger
from models import SummaryFacts

logger = get_logger("summary_eval")

# good days, quests, minutes, minutes before, rest days, steps, sleep
WEEKS: tuple[tuple[int, int, int, int, int, int | None, int | None], ...] = (
    (4, 12, 95, 60, 1, 6234, 432),
    (0, 0, 0, 0, 0, None, None),
    (0, 1, 0, 120, 0, None, 310),
    (1, 3, 10, 0, 0, 2100, None),
    (7, 24, 320, 310, 0, 11020, 465),
    (2, 6, 0, 45, 2, None, 400),
    (0, 2, 30, 0, 0, 3050, 350),
    (3, 9, 45, 20, 0, None, None),
    (5, 15, 150, 90, 1, 8000, 370),
    (1, 1, 1, 0, 1, None, None),
)


async def main(url: str) -> None:
    lock = asyncio.Lock()
    written = 0
    for index in range(2 * len(WEEKS)):
        good, quests, minutes, before, rests, steps, sleep = WEEKS[index % len(WEEKS)]
        monday = date(2026, 12, 21) + timedelta(weeks=index)
        facts = SummaryFacts(
            monday.isoformat(), 5, good, quests, minutes, before, rests, steps, sleep
        )
        names = weekly_summary.phrases(facts)
        body = weekly_summary.build_request(facts)
        for attempt in range(SUMMARY_ATTEMPTS):
            content = await ai_client.ask(url, lock, body, SUMMARY_TIMEOUT_S)
            try:
                template = weekly_summary.read_template(content, names)
            except ValueError:
                logger.info("%d refused %d: %s", index, attempt + 1, content)
                continue
            written += 1
            logger.info("%d: %s", index, weekly_summary.summary_text(facts, template))
            break
    logger.info("%d of %d weeks got a text", written, 2 * len(WEEKS))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
