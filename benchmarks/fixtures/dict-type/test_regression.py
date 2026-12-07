from subject import run

def test_contract():
    assert run({'x': 2}) == 2
