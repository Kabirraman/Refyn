from subject import run

import pytest

def test_contract():
    with pytest.raises(ValueError, match='^empty$'):
        run('')
