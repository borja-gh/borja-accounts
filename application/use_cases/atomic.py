from contextlib import nullcontext
from functools import wraps


def atomic_write(method):
    @wraps(method)
    def execute(self, *args, **kwargs):
        transaction = getattr(self.repository, "transaction", nullcontext)
        with transaction():
            return method(self, *args, **kwargs)
    return execute


def atomic_read(method):
    @wraps(method)
    def execute(self, *args, **kwargs):
        transaction = getattr(self.repository, "transaction", None)
        with transaction(write=False) if transaction else nullcontext():
            return method(self, *args, **kwargs)
    return execute
