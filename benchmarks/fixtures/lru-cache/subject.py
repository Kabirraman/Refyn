from functools import lru_cache
@lru_cache(maxsize=None)
def run(x):
    return x * x
