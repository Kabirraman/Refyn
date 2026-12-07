from subject import run

def test_contract():
    assert list(run(iter([]))) == []
