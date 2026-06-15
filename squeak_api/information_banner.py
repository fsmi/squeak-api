from squeak_api.utils.gql_annotations import gql_enum, gql_field, gql_type, gql_input, gql_enum_value
from .scalars import InformationBannerId, Cursor
from enum import Enum

from sqlalchemy import func  # type: ignore[import]
from sqlalchemy.engine.base import Connection  # type: ignore[import]
from strawberry.types import Info
from squeak_api import models

import datetime
import asyncio


from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Tuple
# necessary to break cyclic dependency
if TYPE_CHECKING:
    from squeak_api.context import GQLContext
else:
    GQLContext = Any

@gql_enum
class InformationBannerType(Enum):
    """
    Describes what kind of information is presented by the information banner and how it should be displayed.
    """

    ALERT = gql_enum_value(
        "ALERT",
        """Information Banner has an important message which should be highly visible."""
    )

    INFO = gql_enum_value(
        "INFO",
        """Information Banner has normal a normal message."""
    )

    MAINTENANCE = gql_enum_value(
        "MAINTENANCE",
        """Information Banner has a message regarding site maintenance and should be as high visible as possible."""
    )

    @staticmethod
    def from_model(val: models.InformationBannerType) -> InformationBannerType:
        if val == models.InformationBannerType.ALERT:
            return InformationBannerType.ALERT
        elif val == models.InformationBannerType.INFO:
            return InformationBannerType.INFO
        elif val == models.InformationBannerType.MAINTENANCE:
            return InformationBannerType.MAINTENANCE
        else:
            raise ValueError(f"Invalid value: {val}")

    @staticmethod
    def from_db_str(val: str) -> InformationBannerType:
        if val == "alert":
            return InformationBannerType.ALERT
        elif val == "info":
            return InformationBannerType.INFO
        elif val == "maintenance":
            return InformationBannerType.MAINTENANCE
        else:
            raise ValueError(f"Invalid value: {val}")

    def to_db_str(self) -> str:
        if self == InformationBannerType.ALERT:
            return "alert"
        elif self == InformationBannerType.INFO:
            return "info"
        else:
            assert self == InformationBannerType.MAINTENANCE
            return "maintenance"


@gql_input
class InformationBannerTextInput:
    language_code: str
    text: Optional[str] = None
    title: str

    def __init__(self, language_code: str, title: str, text: Optional[str] = None):
        self.language_code = language_code
        self.title = title
        self.text = text

    def to_db_dict(self, id: Optional[InformationBannerId] = None) -> Dict[str, Any]:
        if id is None:
            return {
                "language_code": self.language_code,
                "title": self.title,
                "content": self.text,
            }
        else: 
            return {
                "banner_id": id,
                "language_code": self.language_code,
                "title": self.title,
                "content": self.text,
            }

@gql_type
class InformationBannerText:
    language_code: str
    text: Optional[str] = None
    title: str

    def __init__(self, language_code: str, title: str, text: Optional[str] = None):
        self.language_code = language_code
        self.title = title
        self.text = text

    @staticmethod
    def from_db(row: Any) -> InformationBannerText:
        return InformationBannerText(
            row.language_code, row.title, row.content
        )
    
    def to_db_dict(self, id: Optional[InformationBannerId] = None) -> Dict[str, Any]:
        if id is None:
            return {
                "language_code": self.language_code,
                "title": self.title,
                "content": self.text,
            }
        else: 
            return {
                "banner_id": id,
                "language_code": self.language_code,
                "title": self.title,
                "content": self.text,
            }

@gql_type
class InformationBanner:
    id: InformationBannerId 
    creation_time: datetime.datetime
    start_time: datetime.datetime
    end_time: Optional[datetime.datetime]
    visible_after: Optional[datetime.datetime]
    type: InformationBannerType


    @gql_field
    async def texts(
        self, info: Info[GQLContext, Any]
    ) -> List[InformationBannerText]:
        """The texts and translations of the information banner."""

        return await info.context.texts_of_information_banner.load(
            self.id
        )

    def __init__(
            self, 
            id: InformationBannerId, 
            creation_time: datetime.datetime, 
            start_time: datetime.datetime, 
            end_time: Optional[datetime.datetime],
            visible_after: Optional[datetime.datetime],
            type: InformationBannerType
    ):
        self.id = id
        self.creation_time = creation_time
        self.start_time = start_time
        self.end_time = end_time
        self.visible_after = visible_after
        self.type = type

    
    async def load_eagerly(self, context: GQLContext) -> InformationBanner:
        """
        Loads all data that is otherwise lazily resolved. This allows to return
        the upload even if it was deleted from the database.
        Returns the associated texts.
        """
        texts = await asyncio.gather(
            context.texts_of_information_banner.load(self.id),
        )
        return texts

    @staticmethod
    def from_db(row: Any) -> InformationBanner:
        return InformationBanner(
            InformationBannerId(row.banner_id), 
            row.creation_time, 
            row.start_time, 
            row.end_time,
            row.visible_after,
            InformationBannerType.from_db_str(row.kind)
        )
    
    @staticmethod
    def from_model(model: models.InformationBanner) -> InformationBanner:
        return InformationBanner(
            model.banner_id, 
            model.creation_time, 
            model.start_time, 
            model.end_time,
            model.visible_after,
            InformationBannerType.from_model(model.kind)
        )
    
@gql_type
class InformationBannerCursor:
    results: List[InformationBanner]
    cursor: Optional[Cursor]
    total_available: int = gql_field(
        """Number of available results (starting with the first result)."""
    )

    def __init__(
        self,
        results: List[InformationBanner],
        cursor: Optional[Cursor],
        total_available: int,
    ):
        assert not cursor or isinstance(cursor, Cursor)
        self.results = results
        self.cursor = cursor
        self.total_available = total_available

