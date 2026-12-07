from subject import run

def test_contract(tmp_path):
    p = tmp_path / 'input.txt'
    p.write_text('é\n', encoding='utf-8')
    assert run(p) == 'é\n'
