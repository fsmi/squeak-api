import pytest

from squeak_api import Semester, SemesterKind


def test_serialize_semester():
    assert str(Semester(SemesterKind.WS, 2020)) == "WS 2020"
    assert str(Semester(SemesterKind.SS, 2011)) == "SS 2011"


def test_parse_semester():
    assert Semester.parse("WS 2020") == Semester(SemesterKind.WS, 2020)
    assert Semester.parse("SS 21") == Semester(SemesterKind.SS, 2021)
    with pytest.raises(ValueError):
        Semester.parse("abc")
    with pytest.raises(ValueError):
        Semester.parse("WW 2020")
    with pytest.raises(ValueError):
        Semester.parse("WWS 2020")
    with pytest.raises(ValueError):
        Semester.parse("WS00")
    with pytest.raises(ValueError):
        Semester.parse("WS 1")
    with pytest.raises(ValueError):
        Semester.parse("WS 333")
    with pytest.raises(ValueError):
        Semester.parse("WS 55555")


def test_compare_semester():
    assert Semester.parse("WS 20") == Semester.parse("WS 2020")
    assert Semester.parse("WS 20") < Semester.parse("SS 21")
    assert Semester.parse("SS 21") < Semester.parse("WS 21")
    assert Semester.parse("SS 21") <= Semester.parse("SS 21")
    assert not (Semester.parse("SS 21") < Semester.parse("SS 21"))
