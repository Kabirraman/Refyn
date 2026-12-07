from subject import run

def test_contract():
    assert run({-1, 0}) == [-1, 0]
