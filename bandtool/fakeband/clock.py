"""An asyncio loop whose clock jumps instead of waiting: ten minutes with a pretend band take seconds."""
import asyncio
import selectors


class _Jump:
    def __init__(self):
        self.real, self.t = selectors.DefaultSelector(), 1000.0

    def select(self, timeout=None):
        got = self.real.select(0)
        if not got and timeout and timeout > 0:
            self.t += timeout
        return got

    def __getattr__(self, name):
        return getattr(self.real, name)


class FastLoop(asyncio.SelectorEventLoop):
    def __init__(self):
        self._jump = _Jump()
        super().__init__(self._jump)

    def time(self):
        return self._jump.t


def run(coroutine):
    loop = FastLoop()
    try:
        return loop.run_until_complete(coroutine)
    finally:
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.close()
