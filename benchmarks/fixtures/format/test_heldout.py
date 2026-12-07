from subject import run

def test_contract():
    assert run('{x}') == 'item: {x}'
