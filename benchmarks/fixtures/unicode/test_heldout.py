from subject import run

def test_contract():
    assert run('é') == 'prefixé'
