import io

def run(path, reader=None):
    handle = io.open(path, "r", encoding="utf-8")
    try:
        return handle.read() if reader is None else reader(handle)
    finally:
        handle.close()
