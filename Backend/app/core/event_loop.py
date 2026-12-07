"""Windows event-loop selection (Phase 5 audit fix, 2026-12-05).

Playwright starts its driver as a subprocess
(``asyncio.create_subprocess_exec``). On Windows only
``ProactorEventLoop`` supports subprocesses — a ``SelectorEventLoop``
raises ``NotImplementedError`` from
``BaseEventLoop._make_subprocess_transport``. Python's docs say
Proactor has been the Windows default since 3.8, but in practice
the runtime can end up with a Selector loop (proven twice by
Alan's backend traces: POST /audits → ``async_playwright().start()``
→ ``NotImplementedError`` — Playwright 1.65.3 was installed, so
this was not a missing package or a missing Chromium).

Why the first fix (2026-12-05 15:29) did NOT take effect: it set
the global event-loop *policy* at import time, but uvicorn >= 0.36
never consults the policy — ``Server.run()`` passes an explicit
loop factory to ``asyncio.Runner`` (``config.get_loop_factory()``),
and with ``--reload`` uvicorn's own asyncio factory picks
``SelectorEventLoop`` on Windows (``loops/asyncio.py``: Proactor
only ``if sys.platform == "win32" and not use_subprocess``). The
policy lever is the wrong lever for uvicorn; the *factory* is the
real one. On Windows dev, run::

    uvicorn app.main:app --reload --port 8000 \
        --loop app.core.event_loop:windows_proactor_loop_factory

(Running without ``--reload`` also works: uvicorn then picks
Proactor by itself on Windows.) ``ensure_windows_proactor_loop()``
is kept as-is — it is harmless, and it still helps any plain
``asyncio.run`` path — but it does NOT fix the uvicorn server.

Event-loop policies are deprecated since Python 3.14 (removed in
3.16), so the DeprecationWarning is suppressed locally around the
set call. The factory below is the non-deprecated mechanism
(3.12+): uvicorn calls it (for built-in loop names, with
``use_subprocess=...``; for a custom ``--loop`` import it is
passed straight to ``asyncio.Runner``, which calls it with no
arguments), and the RQ worker passes the factory itself to
``asyncio.run``.
"""

from __future__ import annotations

import asyncio
import sys
import warnings


def ensure_windows_proactor_loop() -> None:
    """Force the Proactor event-loop policy on Windows.

    No-op on other platforms. Call at import time — before any
    plain ``asyncio.run`` creates its loop. NOTE: this does NOT
    affect the uvicorn server (uvicorn >= 0.36 passes an explicit
    loop factory to ``asyncio.Runner`` and never consults the
    policy); for uvicorn use :func:`windows_proactor_loop_factory`
    via ``--loop`` instead.
    """
    if sys.platform != "win32":
        return
    policy_cls = getattr(asyncio, "WindowsProactorEventLoopPolicy", None)
    if policy_cls is None:
        return
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        asyncio.set_event_loop_policy(policy_cls())


def windows_proactor_loop_factory(use_subprocess: bool = False):
    """Loop factory for uvicorn's ``--loop`` and for ``asyncio.run``.

    Returns a loop *instance*: ``asyncio.ProactorEventLoop()`` on
    Windows, **whatever** ``use_subprocess`` is — uvicorn calls the
    factory with ``use_subprocess=True`` when ``--reload`` (or
    multiple workers) is on, and its own asyncio factory would
    answer Selector in that case. Returns
    ``asyncio.SelectorEventLoop()`` elsewhere (the default on
    Linux/macOS).

    The return value must be an instance, not the loop class:
    ``asyncio.Runner`` calls the factory once with no arguments
    and uses the return value AS the loop. (uvicorn's own built-in
    factories return a class only because ``get_loop_factory``
    calls them first and hands the class to Runner, which then
    instantiates it — for a custom ``--loop`` import uvicorn
    passes the import straight through uncalled, so a class here
    would be treated as the loop itself and crash at startup.)
    Callers pass this function itself —
    ``loop_factory=windows_proactor_loop_factory`` — not the
    result of calling it.
    """
    if sys.platform == "win32":
        return asyncio.ProactorEventLoop()
    return asyncio.SelectorEventLoop()
