from django.core.cache import cache

LIMIT = 5
WINDOW = 300  # seconds


def _key(kind, name):
    return f'attempts:{kind}:{str(name).lower()}'.replace(' ', '_')


def blocked(kind, name):
    return cache.get(_key(kind, name), 0) >= LIMIT


def record(kind, name):
    key = _key(kind, name)
    cache.add(key, 0, WINDOW)
    cache.incr(key)


def clear(kind, name):
    cache.delete(_key(kind, name))
