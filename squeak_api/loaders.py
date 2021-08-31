"""
Defines functions for lazily loading data of requested fields.
Each of these functions is used to create a DataLoader that can be
used by the corresponding resolver functions.
"""
from typing import Any, Iterable, List, Tuple
from uuid import UUID

from sqlalchemy import func, select

from . import (DocumentId, Examiner, ExaminerId, Faculty, FacultyId, Lecture,
               LectureId, database)
from .database import (document_examiner, document_lecture, examiners,
                       faculties, lecture_alias, lectures)


def _into_tuples(
    ids: List[UUID], *args: List[Any]
) -> Iterable[Tuple[UUID, Tuple[Any, ...]]]:
    """
    Converts a tuple of lists into an iterable of tuples.
    """
    array_len = len(args[0])
    for i in range(0, array_len):
        vals = []
        for array in args:
            vals.append(array[i])
        yield ids[i], tuple(vals)


def _lecture_list(
    l_ids: List[UUID],
    l_names: List[str],
    l_comments: List[str],
) -> List[Lecture]:
    return [
        Lecture(
            LectureId(l_id),
            l_name,
            comment,
        )
        for l_id, (l_name, comment) in _into_tuples(l_ids, l_names, l_comments)
    ]


def _examiner_list(ids: List[UUID], names: List[str]) -> List[Examiner]:
    return [
        Examiner(ExaminerId(id), name)
        for id, (name,) in _into_tuples(ids, names)
    ]


async def load_lectures_of_document(
    keys: List[DocumentId],
) -> List[List[Lecture]]:
    with database.connect() as connection:
        stmt = (
            select(
                document_lecture.c.document_id,
                func.array_agg(
                    lectures.c.lecture_id,
                ),
                func.array_agg(
                    lectures.c.name,
                ),
                func.array_agg(
                    lectures.c.comment,
                ),
            )
            .select_from(
                document_lecture.join(
                    lectures,
                    document_lecture.c.lecture_id == lectures.c.lecture_id,
                )
            )
            .where(document_lecture.c.document_id.in_(keys))
            .group_by(document_lecture.c.document_id)
        )
        result = connection.execute(stmt)

        mapping = {}
        for d_id, l_ids, l_names, l_comments in result:
            current_lectures = _lecture_list(l_ids, l_names, l_comments)
            mapping[d_id] = current_lectures

    # TODO: handling of invalid database state (i.e. no result found for id)
    return [mapping[id] for id in keys]


async def load_examiners_of_document(
    keys: List[DocumentId],
) -> List[List[Examiner]]:
    with database.connect() as connection:
        stmt = (
            select(
                document_examiner.c.document_id,
                func.array_agg(
                    examiners.c.examiner_id,
                ),
                func.array_agg(
                    examiners.c.name,
                ),
            )
            .select_from(
                document_examiner.join(
                    examiners,
                    document_examiner.c.examiner_id == examiners.c.examiner_id,
                )
            )
            .where(document_examiner.c.document_id.in_(keys))
            .group_by(document_examiner.c.document_id)
        )
        result = connection.execute(stmt)

        mapping = {}
        for d_id, e_ids, e_names in result:
            current_examiners = _examiner_list(e_ids, e_names)
            mapping[d_id] = current_examiners

    # TODO: handling of invalid database state (i.e. no result found for id)
    return [mapping[id] for id in keys]


async def load_aliases_of_lecture(keys: List[LectureId]) -> List[List[str]]:
    with database.connect() as connection:
        stmt = (
            select(
                lecture_alias.c.lecture_id,
                func.array_agg(
                    lecture_alias.c.alias,
                ),
            )
            .select_from(lecture_alias)
            .where(lecture_alias.c.lecture_id.in_(keys))
            .group_by(lecture_alias.c.lecture_id)
        )
        result = connection.execute(stmt)

        mapping = {}
        for l_id, aliases in result:
            mapping[l_id] = aliases

    return [(mapping.get(id) or []) for id in keys]


async def load_faculty_of_lecture(keys: List[LectureId]) -> List[Faculty]:
    with database.connect() as connection:
        stmt = (
            select(
                lectures.c.lecture_id,
                faculties.c.faculty_id,
                faculties.c.name,
            )
            .select_from(
                lectures.join(
                    faculties, lectures.c.faculty_id == faculties.c.faculty_id
                )
            )
            .where(lectures.c.lecture_id.in_(keys))
        )
        result = connection.execute(stmt)

        mapping = {}
        for l_id, f_id, f_name in result:
            mapping[l_id] = Faculty(FacultyId(f_id), f_name)

    return [mapping[id] for id in keys]
