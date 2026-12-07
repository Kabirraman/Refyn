from subject import run

def test_contract():
    assert list(run([2, 3])) == [2, 3]
