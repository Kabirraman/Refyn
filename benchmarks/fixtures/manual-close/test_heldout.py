import pytest
from subject import run

def test_reader_failure_still_closes_file(tmp_path):
    path = tmp_path / "empty"
    path.touch()
    observed = []
    def fail(handle):
        observed.append(handle)
        raise LookupError("reader failed")
    with pytest.raises(LookupError, match="reader failed"):
        run(path, fail)
    assert observed[0].closed
