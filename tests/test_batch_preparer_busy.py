from fieldkit.method import batch


class _Lock:
    def __init__(self, free):
        self.free, self.released = free, False

    def take(self):
        return self.free

    def release(self):
        self.released = True


def test_preparer_busy_reads_the_lock():
    free, held = _Lock(True), _Lock(False)
    assert batch.preparer_busy(".", lock=free) is False and free.released
    assert batch.preparer_busy(".", lock=held) is True and not held.released


def test_preparer_busy_unreadable_is_none():
    class Bad:
        def take(self):
            raise OSError("no")
    assert batch.preparer_busy(".", lock=Bad()) is None
