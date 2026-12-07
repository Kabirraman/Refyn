from typing import List


def labels(values: List[int]) -> List[str]:
    return ["item-%s" % value for value in values]
