from subject import run

def test_contract():
    assert run(b'abc') == '900150983cd24fb0d6963f7d28e17f72'
