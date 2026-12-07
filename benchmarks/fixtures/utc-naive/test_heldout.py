from subject import run

def test_contract():
    assert run(1).tzinfo is None
