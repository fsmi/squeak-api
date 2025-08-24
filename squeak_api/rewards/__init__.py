"""
Upload reward policies.
"""

from abc import ABC, abstractmethod
from typing import Dict, List

from sqlalchemy.engine.base import Connection  # type: ignore[import]

from squeak_api.document import RewardCategory
from squeak_api.scalars import LectureId, Money, UploadId


class UploadRewardPolicy(ABC):
    """
    A policy for providing rewards for uploads.
    """

    @abstractmethod
    def __init__(self, config: Dict[str, str]):
        """
        The __init__ function is passed the [rewards] section of the config.
        """
        pass

    @abstractmethod
    def rewards_for_lectures(
        self, connection: Connection, lecture_ids: List[LectureId]
    ) -> List[List[RewardCategory]]:
        """
        Given a list of lecture ids, returns for which of the lectures and
        which types of documents a reward is available.
        I.e., per lecture this method returns a list of document types. For
        each upload for this lecture where its type is included in the list, a
        reward is available.
        """
        pass

    @abstractmethod
    def reward_available(
        self, connection: Connection, upload_ids: List[UploadId]
    ) -> List[bool]:
        """
        Whether a reward is available for the list of uploads according
        to the policy.

        The return value may be inconsistent to
        `reward_available_for_lectures` e.g. if the reward is still available
        for uploads that are created a few days too late.
        """
        pass

    @abstractmethod
    def reward_value(self, upload_id: UploadId) -> Money:
        """
        The value of the reward for a specific upload. Should remain
        consistent from the creation of the upload until the payout of the
        reward.
        """
        # Note: more complex policies for reward values are not yet supported
        pass
