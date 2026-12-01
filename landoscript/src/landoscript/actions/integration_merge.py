import logging
from dataclasses import dataclass
from typing import Optional

from aiohttp import ClientSession

from landoscript.lando import LandoAction

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class IntegrationMergeInfo:
    from_branch: str
    to_branch: str
    revision: Optional[str] = None


async def run(session: ClientSession, integration_info: IntegrationMergeInfo) -> list[LandoAction]:
    pass
