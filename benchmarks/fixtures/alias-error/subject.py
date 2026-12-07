def run(x):
    try:
        if x: raise IOError('bad')
    except OSError as e:
        return str(e)
    return 'ok'
