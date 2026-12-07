import io
def run(path):
    with io.open(path, 'r', encoding='utf-8') as f:
        return f.read()
