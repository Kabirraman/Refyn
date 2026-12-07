from subject import run

def test_contract():
    assert [run(i) for i in (-1, 0, 2)] == ['negative', 'zero', 'even']
