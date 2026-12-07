from subject import run

def test_reads_utf8(tmp_path):
    path = tmp_path / "data.txt"
    path.write_text("café", encoding="utf-8")
    assert run(path) == "café"
