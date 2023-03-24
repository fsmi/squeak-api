from typing import Dict, List

from sqlalchemy.engine.base import Connection  # type: ignore[import]

from squeak_api.document import DocumentType
from squeak_api.scalars import LectureId, Money, UploadId

from . import UploadRewardPolicy


class NoRewards(UploadRewardPolicy):
    def __init__(self, config: Dict[str, str]):
        pass

    def rewards_for_lectures(
        self, connection: Connection, lecture_ids: List[LectureId]
    ) -> List[List[DocumentType]]:
        return [[] for _ in lecture_ids]

    def reward_available(
        self, connection: Connection, upload_ids: List[UploadId]
    ) -> List[bool]:
        return [False for _ in upload_ids]

    def reward_value(
        self, connection: Connection, upload_id: UploadId
    ) -> Money:
        raise ValueError("There are no rewards available!")  # pragma: no cover
