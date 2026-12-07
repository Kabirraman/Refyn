import hashlib
def run(x):
    return hashlib.md5(x).hexdigest()
