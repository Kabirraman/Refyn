from subject import run

def test_contract():
    assert run({3, 1}) == [1, 3]
