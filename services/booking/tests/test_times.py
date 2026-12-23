from app.times import free_slots
from helpers import at


def test_free_slots():
    day = at(8), at(20)
    assert free_slots(*day, []) == [day]
    assert free_slots(*day, [(at(10), at(12)), (at(12), at(13))]) == [(at(8), at(10)), (at(13), at(20))]
    assert free_slots(*day, [(at(7), at(9)), (at(19), at(22))]) == [(at(9), at(19))]
    assert free_slots(*day, [(at(7), at(21))]) == []
