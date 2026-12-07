from subject import run

def test_contract():
    assert run({'a': -2, 'b': 2}) == 0
