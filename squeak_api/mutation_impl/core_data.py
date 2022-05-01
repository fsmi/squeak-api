"""
Implementation of mutation endpoints related to core data,
i.e. documents, lectures and examiners.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from squeak_api import database
from squeak_api.database import lectures
from squeak_api.document import Lecture, LectureInput
from squeak_api.error import GeneralError, InvalidIdError, map_error

# define possible errors
lecture_errors = (InvalidIdError, GeneralError)


def create_lecture(
    data: LectureInput,
    validated: bool,
) -> Lecture | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = lectures.insert(
                dict(data.to_db(), validated=validated)
            ).returning(
                lectures.c.lecture_id,
                lectures.c.name,
                lectures.c.validated,
                lectures.c.comment,
            )
            result = Lecture.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, lecture_errors)
