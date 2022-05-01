"""
Implementation of mutation endpoints related to core data,
i.e. documents, lectures and examiners.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from sqlalchemy.exc import NoResultFound  # type: ignore[import]

from squeak_api import database
from squeak_api.database import lectures
from squeak_api.document import Lecture, LectureInput
from squeak_api.error import DataKind, GeneralError, InvalidIdError, map_error
from squeak_api.scalars import LectureId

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


def update_lecture(
    lecture_id: LectureId,
    data: LectureInput,
) -> Lecture | InvalidIdError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = lectures.update(
                lectures.c.lecture_id == lecture_id,
                values=data.to_db(),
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
            invalid_id = InvalidIdError(DataKind.LECTURE, lecture_id)
            return map_error(e, lecture_errors, {NoResultFound: invalid_id})
