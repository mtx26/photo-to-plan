"""Long calculations shared between processes: Python runs one thread at a time, so that several AIs would otherwise wait for one processor."""
import functools
import multiprocessing
import os
import threading
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

_pools, _lock = {}, threading.Lock()
_plans = {}  # {a plan: which of the processes that keep what they worked out before has it}


class Turns:
    """Calls that work at the same time, `most` of them. A quarter of the places is kept for quick ones, and a free place goes to who holds
    the fewest: one AI that asks for many long ones does not keep the others waiting."""
    def __init__(self, most):
        self.most, self.lock, self.waiting, self.at_work = most, threading.Lock(), [], []

    def submit(self, who, quick, work):
        o = Future(), who, quick, work
        with self.lock:
            self.waiting.append(o)
            self._start()
        return o[0]

    def _start(self):
        while len(self.at_work) < self.most:
            room = sum(not quick for _, _, quick, _ in self.at_work) < self.most - self.most // 4
            if not (L := [o for o in self.waiting if room or o[2]]):
                return
            o = min(L, key=lambda o: sum(a[1] == o[1] for a in self.at_work))  # the first come of them
            self.waiting.remove(o)
            self.at_work.append(o)
            threading.Thread(target=self._do, args=(o,), daemon=True).start()

    def _do(self, o):
        try:
            o[0].set_result(o[3]())
        except BaseException as e:  # told to who waits for it
            o[0].set_exception(e)
        finally:
            with self.lock:
                self.at_work.remove(o)
                self._start()


def _ready():
    from . import ai  # noqa: F401  first of all: `solid_ai`, which a work may be of, is made of what it holds
    # a process that outlives the editor, when that one is killed, would wait for work for ever
    threading.Thread(target=lambda: (multiprocessing.parent_process().join(), os._exit(0)), daemon=True).start()


def _drop(pool):
    with _lock:
        for k in [k for k, p in _pools.items() if p is pool]:
            del _pools[k]


def ask(workers, work, *args, here=None, apart=None):
    """Gives this work to a process that is free, and returns what waits for its result. With one worker it is done by who waits, by `here`
    when that is quicker. `apart`, the file of a plan or the name of a work: always by the same process, which kept what it worked out before for that one. Half of
    the processes are for that, each with its share of the plans: the copies where AIs try something would otherwise wait for one another."""
    here = here or (lambda: work(*args))
    if workers < 2:
        return here
    with _lock:  # started afresh, not copied: a copy of a server with threads can stop for ever
        half = workers // 2
        which = 1 + _plans.setdefault(apart, len(_plans)) % half if apart else 0
        if which not in _pools:
            _pools[which] = ProcessPoolExecutor(1 if apart else workers - half, multiprocessing.get_context("spawn"), _ready)
        pool = _pools[which]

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


def once(most):
    """`lru_cache`, where those who ask for the same thing at the same time wait for the first of them: after each change of a plan, ten AIs
    would otherwise have the same long work done ten times."""
    def of(work):
        kept, lock, busy = functools.lru_cache(most)(work), threading.Lock(), {}

        def asked(*args):
            with lock:
                turn = busy.setdefault(args, threading.Lock())
            with turn:
                try:
                    return kept(*args)
                finally:
                    with lock:
                        busy.pop(args, None)
        asked.cache_clear, asked.cache_info = kept.cache_clear, kept.cache_info
        return functools.wraps(work)(asked)
    return of


def run(workers, work, *args, apart=None):
    return ask(workers, work, *args, apart=apart)()


def stop():
    for pool in list(_pools.values()):
        _drop(pool)
        pool.shutdown()
