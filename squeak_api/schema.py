from typing import List

import strawberry
from sqlalchemy import select  # type: ignore[import]

from . import LectureId, cfg, database
from .database import lectures
from .document import Lecture
from .utils.gql_annotations import gql_field, gql_type


@gql_type
class Config:
    @gql_field
    def site_name(self) -> str:
        return cfg.general.site_name


@gql_type
class Query:
    @gql_field
    def config(self) -> Config:
        return Config()

    @gql_field
    def lectures(self) -> List[Lecture]:
        """Returns a list of all available lectures."""

        with database.connect() as connection:
            stmt = select(
                lectures.c.lecture_id, lectures.c.name, lectures.c.comment
            ).select_from(lectures)
            result = connection.execute(stmt)
            return [
                Lecture(LectureId(id), name, comment)
                for id, name, comment in result
            ]


schema = strawberry.Schema(query=Query)
