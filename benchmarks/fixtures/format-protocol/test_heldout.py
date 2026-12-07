from subject import run

def test_preserves_str_protocol_and_tuple_shape():
    class Value:
        def __str__(self):
            return "str-value"
        def __format__(self, spec):
            return "format-value"
    assert run(Value()) == "value=str-value"
    assert run((1, 2)) == "value=(1, 2)"
