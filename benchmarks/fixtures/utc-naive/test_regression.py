from subject import run

def test_contract():
    assert run(0).isoformat() == '1970-01-01T00:00:00'
