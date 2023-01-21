import uuid

import pytest

from squeak_api import database
from squeak_api.context import GQLContext
from squeak_api.database import examiners, faculties, lecture_alias, lectures
from squeak_api.permission import Permission
from squeak_api.schema import schema

from .test_db import create_examiner, create_lecture, setup_db
from .utils.auth import context_with_permissions

FACULTY_0 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()

long_string = "".join(["x" for x in range(0, 1000)])

_lecture_result = """
    ... on Lecture {
        id
        displayName
        aliases
        comment
        validated
    }
    ... on InvalidIdError {
        errorCode
        dataKind
        invalidId
    }
    ... on Error {
        errorCode
    }
"""

_examiner_result = """
    ... on Examiner {
        id
        displayName
        name
        prename
        institute
        validated
    }
    ... on Error {
        errorCode
    }
"""


def _context() -> GQLContext:
    all_permissions = [p for p in Permission.__members__.values()]
    return context_with_permissions(all_permissions)


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_core_data_mutations")
def setup_data():
    with database.connect() as con:
        con.execute(
            faculties.insert(),
            [{"faculty_id": FACULTY_0, "name": "Info"}],
        )
        con.execute(
            lectures.insert(),
            [create_lecture(LECTURE_0, "GBI", FACULTY_0)],
        )
        con.execute(
            lecture_alias.insert(),
            [{"lecture_id": LECTURE_0, "alias": "Grundbegriffe"}],
        )
        con.execute(
            examiners.insert(),
            [create_examiner(EXAMINER_0, "Worsch")],
        )
        con.commit()


async def _unvalidated_lecture_query(name, f_id=FACULTY_0):
    query = f"""
        mutation {{
            createUnvalidatedLecture(name: "{name}", facultyId: "{f_id}") {{
                {_lecture_result}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_create_unvalidated_lecture():
    response = await _unvalidated_lecture_query("lecture x")
    result = response.data["createUnvalidatedLecture"]
    assert result["displayName"] == "lecture x"
    assert result["aliases"] == []
    assert result["comment"] is None
    assert result["validated"] is False

    response = await _unvalidated_lecture_query("")
    error = response.data["createUnvalidatedLecture"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _unvalidated_lecture_query("GBI")
    error = response.data["createUnvalidatedLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    faculty_id = uuid.uuid4()
    response = await _unvalidated_lecture_query("lecture y", faculty_id)
    error = response.data["createUnvalidatedLecture"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "FACULTY"
    assert error["invalidId"] == str(faculty_id)

    response = await _unvalidated_lecture_query("Grundbegriffe")
    error = response.data["createUnvalidatedLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _unvalidated_lecture_query(long_string)
    error = response.data["createUnvalidatedLecture"]
    assert error["errorCode"] == "STRING_TOO_LARGE"


async def _lecture_query(name, comment=None, f_id=FACULTY_0, validated=True):
    comment_str = "null"
    if comment:
        comment_str = f'"{comment}"'
    query = f"""
        mutation {{
            createLecture(data: {{
                name: "{name}",
                facultyId: "{f_id}",
                comment: {comment_str},
            }}, validated: {str(validated).lower()}) {{
                {_lecture_result}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_create_lecture():
    response = await _lecture_query("Lec x")
    result = response.data["createLecture"]
    assert result["displayName"] == "Lec x"
    assert result["aliases"] == []
    assert result["comment"] is None
    assert result["validated"] is True

    response = await _lecture_query("Lec y", "comment", validated=False)
    result = response.data["createLecture"]
    assert result["displayName"] == "Lec y"
    assert result["aliases"] == []
    assert result["comment"] == "comment"
    assert result["validated"] is False

    response = await _lecture_query("")
    error = response.data["createLecture"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _lecture_query("GBI")
    error = response.data["createLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    faculty_id = uuid.uuid4()
    response = await _lecture_query("Lec z", f_id=faculty_id)
    error = response.data["createLecture"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "FACULTY"
    assert error["invalidId"] == str(faculty_id)

    response = await _lecture_query("Grundbegriffe")
    error = response.data["createLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _lecture_query(long_string)
    error = response.data["createLecture"]
    assert error["errorCode"] == "STRING_TOO_LARGE"


def _update_input_to_str(input):
    result = "null"
    if input:
        result = "{value: null}"
        if input["value"]:
            result = f"""{{value: "{input['value']}" }}"""
    return result


async def _update_lecture_query(l_id, name=None, f_id=None, comment=None):
    name_str = "null"
    if name is not None:
        name_str = f'"{name}"'
    f_id_str = "null"
    if f_id:
        f_id_str = f'"{f_id}"'
    comment_str = _update_input_to_str(comment)
    query = f"""
        mutation {{
            updateLecture(lectureId: "{l_id}",
                data: {{
                    name: {name_str},
                    facultyId: {f_id_str},
                    comment: {comment_str},
                }}) {{
                    {_lecture_result}
                }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_update_lecture():
    id = (await _lecture_query("Tmp Lecture")).data["createLecture"]["id"]

    response = await _update_lecture_query(id, "new name")
    result = response.data["updateLecture"]
    assert result["displayName"] == "new name"
    assert result["aliases"] == []
    assert result["comment"] is None
    assert result["validated"] is True

    response = await _update_lecture_query(
        id, "third name", comment={"value": "comment"}
    )
    result = response.data["updateLecture"]
    assert result["displayName"] == "third name"
    assert result["comment"] == "comment"

    response = await _update_lecture_query(id)
    result = response.data["updateLecture"]
    assert result["displayName"] == "third name"
    assert result["comment"] == "comment"

    response = await _update_lecture_query(id, comment={"value": None})
    result = response.data["updateLecture"]
    assert result["comment"] is None

    response = await _update_lecture_query(id, "")
    error = response.data["updateLecture"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _update_lecture_query(id, "Grundbegriffe")
    error = response.data["updateLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _update_lecture_query(id, long_string)
    error = response.data["updateLecture"]
    assert error["errorCode"] == "STRING_TOO_LARGE"

    random_id = uuid.uuid4()
    response = await _update_lecture_query(id, "lec a", f_id=random_id)
    error = response.data["updateLecture"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "FACULTY"
    assert error["invalidId"] == str(random_id)

    response = await _update_lecture_query(random_id, "lec a")
    error = response.data["updateLecture"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "LECTURE"
    assert error["invalidId"] == str(random_id)

    response = await _lecture_query("third name")
    error = response.data["createLecture"]
    assert error["errorCode"] == "DUPLICATE_NAME"


async def _update_aliases_query(l_id, aliases, remove_existing=False):
    aliases_str = ", ".join([f'"{alias}"' for alias in aliases])
    query = f"""
        mutation {{
            updateLectureAliases(lectureId: "{l_id}", aliases: [{aliases_str}],
                removeExisting: {str(remove_existing).lower()}) {{
                    {_lecture_result}
                }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_update_aliases():
    id = (await _lecture_query("Tmp")).data["createLecture"]["id"]

    response = await _update_aliases_query(id, ["alias1"])
    result = response.data["updateLectureAliases"]
    assert result["aliases"] == ["alias1"]

    response = await _update_aliases_query(id, [])
    result = response.data["updateLectureAliases"]
    assert result["aliases"] == ["alias1"]

    response = await _update_aliases_query(
        id, ["alias1"], remove_existing=True
    )
    result = response.data["updateLectureAliases"]
    assert result["aliases"] == ["alias1"]

    response = await _update_aliases_query(id, [""])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _update_aliases_query(id, ["GBI"])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _update_aliases_query(
        id, ["A", "A"], remove_existing=True
    )
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _update_aliases_query(id, ["alias1"])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _update_aliases_query(id, [long_string])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "STRING_TOO_LARGE"

    random_id = uuid.uuid4()
    response = await _update_aliases_query(random_id, [])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "LECTURE"
    assert error["invalidId"] == str(random_id)

    response = await _update_aliases_query(random_id, ["alias1"])
    error = response.data["updateLectureAliases"]
    assert error["errorCode"] == "DUPLICATE_NAME"


async def _validate_lecture_query(l_id):
    query = f"""
        mutation {{
            validateLecture(lectureId: "{l_id}") {{
                ... on Lecture {{ validated }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_validate_lecture():
    id = (await _lecture_query("Unvalidated")).data["createLecture"]["id"]

    response = await _validate_lecture_query(id)
    result = response.data["validateLecture"]
    assert result["validated"]

    response = await _validate_lecture_query(id)
    result = response.data["validateLecture"]
    assert result["validated"]

    random_id = uuid.uuid4()
    response = await _validate_lecture_query(random_id)
    error = response.data["validateLecture"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "LECTURE"
    assert error["invalidId"] == str(random_id)


async def _unvalidated_examiner_query(name, prename=None, institute=None):
    prename_str = "null"
    if prename:
        prename_str = f'"{prename}"'
    institute_str = "null"
    if institute:
        institute_str = f'"{institute}"'
    query = f"""
        mutation {{
            createUnvalidatedExaminer(name: "{name}", prename: {prename_str},
                                      institute: {institute_str}) {{
                {_examiner_result}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_create_unvalidated_examiner():
    response = await _unvalidated_examiner_query("examiner x")
    result = response.data["createUnvalidatedExaminer"]
    assert result["displayName"] == "examiner x"
    assert result["prename"] is None
    assert result["institute"] is None
    assert result["validated"] is False

    response = await _unvalidated_examiner_query("examiner x", institute="inf")
    result = response.data["createUnvalidatedExaminer"]
    assert result["displayName"] == "examiner x (inf)"
    assert result["institute"] == "inf"

    response = await _unvalidated_examiner_query("")
    error = response.data["createUnvalidatedExaminer"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _unvalidated_examiner_query("examiner x")
    error = response.data["createUnvalidatedExaminer"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _unvalidated_examiner_query("examiner x", institute="inf")
    error = response.data["createUnvalidatedExaminer"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _unvalidated_examiner_query(long_string)
    error = response.data["createUnvalidatedExaminer"]
    assert error["errorCode"] == "STRING_TOO_LARGE"


async def _examiner_query(name, prename=None, institute=None, validated=True):
    prename_str = "null"
    if prename:
        prename_str = f'"{prename}"'
    institute_str = "null"
    if institute:
        institute_str = f'"{institute}"'
    query = f"""
        mutation {{
            createExaminer(data: {{
                name: "{name}",
                prename: {prename_str},
                institute: {institute_str},
            }}, validated: {str(validated).lower()}) {{
                {_examiner_result}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_create_examiner():
    response = await _examiner_query("examiner y")
    result = response.data["createExaminer"]
    assert result["displayName"] == "examiner y"
    assert result["prename"] is None
    assert result["institute"] is None
    assert result["validated"] is True

    response = await _examiner_query(
        "examiner y", prename="mr", validated=False
    )
    result = response.data["createExaminer"]
    assert result["displayName"] == "mr examiner y"
    assert result["prename"] == "mr"
    assert result["validated"] is False

    response = await _examiner_query("")
    error = response.data["createExaminer"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _examiner_query("examiner y")
    error = response.data["createExaminer"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _examiner_query("examiner y", prename="mr")
    error = response.data["createExaminer"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _examiner_query(long_string)
    error = response.data["createExaminer"]
    assert error["errorCode"] == "STRING_TOO_LARGE"


async def _update_examiner_query(
    e_id, name=None, prename=None, institute=None
):
    name_str = "null"
    if name is not None:
        name_str = f'"{name}"'
    prename_str = _update_input_to_str(prename)
    institute_str = _update_input_to_str(institute)
    query = f"""
        mutation {{
            updateExaminer(examinerId: "{e_id}",
                data: {{
                    name: {name_str},
                    prename: {prename_str},
                    institute: {institute_str},
                }}) {{
                    ... on Examiner {{
                        id
                        displayName
                        name
                        prename
                        institute
                        validated
                    }}
                    ... on InvalidIdError {{
                        errorCode
                        dataKind
                        invalidId
                    }}
                    ... on Error {{
                        errorCode
                    }}
                }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_update_examiner():
    id = (await _examiner_query("Tmp Examiner")).data["createExaminer"]["id"]

    response = await _update_examiner_query(id, "new name")
    result = response.data["updateExaminer"]
    assert result["displayName"] == "new name"
    assert result["name"] == "new name"
    assert result["prename"] is None
    assert result["institute"] is None
    assert result["validated"] is True

    response = await _update_examiner_query(
        id, "surname", {"value": "prename"}, {"value": "institute"}
    )
    result = response.data["updateExaminer"]
    assert result["displayName"] == "prename surname (institute)"

    response = await _update_examiner_query(
        id, "surname", None, {"value": None}
    )
    result = response.data["updateExaminer"]
    assert result["displayName"] == "prename surname"

    response = await _update_examiner_query(id)
    result = response.data["updateExaminer"]
    assert result["displayName"] == "prename surname"

    response = await _update_examiner_query(id, "")
    error = response.data["updateExaminer"]
    assert error["errorCode"] == "EMPTY_NAME"

    response = await _update_examiner_query(id, "Worsch", {"value": None})
    error = response.data["updateExaminer"]
    assert error["errorCode"] == "DUPLICATE_NAME"

    response = await _update_examiner_query(id, long_string)
    error = response.data["updateExaminer"]
    assert error["errorCode"] == "STRING_TOO_LARGE"

    random_id = uuid.uuid4()
    response = await _update_examiner_query(random_id, "ex x")
    error = response.data["updateExaminer"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "EXAMINER"
    assert error["invalidId"] == str(random_id)


async def _validate_examiner_query(e_id):
    query = f"""
        mutation {{
            validateExaminer(examinerId: "{e_id}") {{
                ... on Examiner {{ validated }}
                ... on InvalidIdError {{
                    errorCode
                    dataKind
                    invalidId
                }}
            }}
        }}
        """
    return await schema.execute(query, context_value=_context())


@pytest.mark.asyncio
async def test_validate_examiner():
    id = (await _examiner_query("Unvalidated")).data["createExaminer"]["id"]

    response = await _validate_examiner_query(id)
    result = response.data["validateExaminer"]
    assert result["validated"]

    response = await _validate_examiner_query(id)
    result = response.data["validateExaminer"]
    assert result["validated"]

    random_id = uuid.uuid4()
    response = await _validate_examiner_query(random_id)
    error = response.data["validateExaminer"]
    assert error["errorCode"] == "INVALID_ID"
    assert error["dataKind"] == "EXAMINER"
    assert error["invalidId"] == str(random_id)
