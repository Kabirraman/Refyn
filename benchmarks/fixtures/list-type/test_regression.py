from subject import run

def test_contract():
    assert run([1, 2]) == [2, 1]
