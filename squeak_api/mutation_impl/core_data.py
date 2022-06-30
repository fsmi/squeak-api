"""
Implementation of mutation endpoints related to core data,
i.e. documents, lectures and examiners.
Also defines the possible errors for the endpoints.
"""
from __future__ import annotations

from typing import List

from sqlalchemy import select  # type: ignore[import]
from sqlalchemy.exc import NoResultFound  # type: ignore[import]

from squeak_api import database
from squeak_api.database import (examiners, insert_if_not_empty, lecture_alias,
                                 lectures)
from squeak_api.document import Examiner, ExaminerInput, Lecture, LectureInput
from squeak_api.error import (DataKind, GeneralError, InvalidIdError,
                              StringTooLargeError, map_error, possible_errors)
from squeak_api.scalars import ExaminerId, LectureId

# define possible errors
lecture_errors = (InvalidIdError, GeneralError, StringTooLargeError)
create_examiner_errors = (GeneralError, StringTooLargeError)
update_examiner_errors = (
    InvalidIdError,
    GeneralError,
    StringTooLargeError,
)
validate_errors = (InvalidIdError,)


@possible_errors(error_codes=[
    "EMPTY_NAME", "STRING_TOO_LARGE", "DUPLICATE_NAME", "INVALID_ID"
])
def create_lecture(
    data: LectureInput,
    validated: bool,
) -> Lecture | InvalidIdError | StringTooLargeError | GeneralError:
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


@possible_errors(error_codes=[
    "EMPTY_NAME", "STRING_TOO_LARGE", "DUPLICATE_NAME", "INVALID_ID"
])
def update_lecture(
    lecture_id: LectureId,
    data: LectureInput,
) -> Lecture | InvalidIdError | StringTooLargeError | GeneralError:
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


@possible_errors(error_codes=[
    "EMPTY_NAME", "STRING_TOO_LARGE", "DUPLICATE_NAME", "INVALID_ID"
])
def update_lecture_aliases(
    lecture_id: LectureId,
    aliases: List[str],
    remove_existing: bool,
) -> Lecture | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            if remove_existing:
                connection.execute(
                    lecture_alias.delete(
                        lecture_alias.c.lecture_id == lecture_id
                    )
                )

            insert_if_not_empty(
                connection,
                lecture_alias,
                [
                    {"lecture_id": lecture_id, "alias": alias}
                    for alias in aliases
                ],
            )
            stmt = (
                select(
                    lectures.c.lecture_id,
                    lectures.c.name,
                    lectures.c.validated,
                    lectures.c.comment,
                )
                .select_from(lectures)
                .where(lectures.c.lecture_id == lecture_id)
            )
            result = Lecture.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.LECTURE, lecture_id)
            return map_error(e, lecture_errors, {NoResultFound: invalid_id})


@possible_errors(error_codes=["INVALID_ID"])
def validate_lecture(lecture_id: LectureId) -> Lecture | InvalidIdError:
    with database.connect() as connection:
        try:
            stmt = lectures.update(
                lectures.c.lecture_id == lecture_id,
                values={"validated": True},
            ).returning(
                lectures.c.lecture_id,
                lectures.c.name,
                lectures.c.validated,
                lectures.c.comment,
            )
            result = Lecture.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except NoResultFound:
            connection.rollback()
            return InvalidIdError(DataKind.LECTURE, lecture_id)


@possible_errors(
    error_codes=["EMPTY_NAME", "STRING_TOO_LARGE", "DUPLICATE_NAME"]
)
def create_examiner(
    data: ExaminerInput,
    validated: bool,
) -> Examiner | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = examiners.insert(
                dict(data.to_db(), validated=validated)
            ).returning(
                examiners.c.examiner_id,
                examiners.c.name,
                examiners.c.validated,
                examiners.c.prename,
                examiners.c.institute,
            )
            result = Examiner.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            return map_error(e, create_examiner_errors)


@possible_errors(error_codes=[
    "EMPTY_NAME", "STRING_TOO_LARGE", "DUPLICATE_NAME", "INVALID_ID"
])
def update_examiner(
    examiner_id: ExaminerId,
    data: ExaminerInput,
) -> Examiner | InvalidIdError | StringTooLargeError | GeneralError:
    with database.connect() as connection:
        try:
            stmt = examiners.update(
                examiners.c.examiner_id == examiner_id,
                values=data.to_db(),
            ).returning(
                examiners.c.examiner_id,
                examiners.c.name,
                examiners.c.validated,
                examiners.c.prename,
                examiners.c.institute,
            )
            result = Examiner.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except Exception as e:
            connection.rollback()
            invalid_id = InvalidIdError(DataKind.EXAMINER, examiner_id)
            return map_error(
                e, update_examiner_errors, {NoResultFound: invalid_id}
            )


@possible_errors(error_codes=["INVALID_ID"])
def validate_examiner(examiner_id: ExaminerId) -> Examiner | InvalidIdError:
    with database.connect() as connection:
        try:
            stmt = examiners.update(
                examiners.c.examiner_id == examiner_id,
                values={"validated": True},
            ).returning(
                examiners.c.examiner_id,
                examiners.c.name,
                examiners.c.validated,
                examiners.c.prename,
                examiners.c.institute,
            )
            result = Examiner.from_db(connection.execute(stmt).one())
            connection.commit()
            return result

        except NoResultFound:
            connection.rollback()
            return InvalidIdError(DataKind.EXAMINER, examiner_id)
