import hashlib
from typing import List

class Store:
    def digest(self, values: List[bytes]):
        if values:
            return hashlib.md5(values[0]).hexdigest()
        return None

async def fetch(): return None
