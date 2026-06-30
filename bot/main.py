"""Entry point for the Highrise Music Bot."""

import asyncio
import logging

from highrise.__main__ import main, BotDefinition  # type: ignore

import config
from bot import MusicBot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def run() -> None:
    if not config.BOT_TOKEN:
        raise RuntimeError("HIGHRISE_BOT_TOKEN is not set.")
    if not config.ROOM_ID:
        raise RuntimeError("HIGHRISE_ROOM_ID is not set.")

    logger.info("Starting Highrise Music Bot for room %s", config.ROOM_ID)
    asyncio.run(main([BotDefinition(MusicBot(), config.ROOM_ID, config.BOT_TOKEN)]))


if __name__ == "__main__":
    run()
