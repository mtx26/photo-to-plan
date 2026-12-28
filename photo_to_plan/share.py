"""Long calculations shared between processes: Python runs one thread at a time, so that several AIs would otherwise wait for one processor."""
import multiprocessing
import os
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

_pools, _lock = {}, threading.Lock()


def _ready():
    from . import ai  # noqa: F401  first of all: `solid_ai`, which a work may be of, is made of what it holds
    # a process that outlives the editor, when that one is killed, would wait for work for ever
    threading.Thread(target=lambda: (multiprocessing.parent_process().join(), os._exit(0)), daemon=True).start()


def _drop(pool):
    with _lock:
        for k in [k for k, p in _pools.items() if p is pool]:
            del _pools[k]


def ask(workers, work, *args, here=None, apart=False):
    """Gives this work to a process that is free, and returns what waits for its result. With one worker it is done by who waits, by `here`
    when that is quicker. `apart`: always by the same process, which kept what it worked out before."""
    here = here or (lambda: work(*args))
    if workers < 2:
        return here
    with _lock:  # started afresh, not copied: a copy of a server with threads can stop for ever
        if apart not in _pools:
            _pools[apart] = ProcessPoolExecutor(1 if apart else workers - 1, multiprocessing.get_context("spawn"), _ready)
        pool = _pools[apart]

    def wait():
        try:
            return asked.result()
        except BrokenProcessPool:  # stopped, for want of memory perhaps: done here, and the next ones by new processes
            _drop(pool)
            return here()
    try:
        asked = pool.submit(work, *args)
    except BrokenProcessPool:
        _drop(pool)
        return here
    return wait


def run(workers, work, *args, apart=False):
    return ask(workers, work, *args, apart=apart)()


def stop():
    for pool in list(_pools.values()):
        _drop(pool)
        pool.shutdown()
