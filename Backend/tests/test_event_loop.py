"""Windows Proactor event-loop policy (2026-12-05).

Playwright starts its driver as a subprocess, which only
ProactorEventLoop supports on Windows. The API forces the Proactor
policy at import time (``main.py``) and the worker passes a Proactor
loop factory to ``asyncio.run``. These tests run on Linux (the
dev machine here), so ``sys.platform`` and the Windows-only
``asyncio`` attributes are monkeypatched.
"""

from __future__ import annotations

import asyncio
import warnings

from app.core.event_loop import (
    ensure_windows_proactor_loop,
    windows_proactor_loop_factory,
)


class _FakePolicy(asyncio.AbstractEventLoopPolicy):
    """Stand-in for asyncio.WindowsProactorEventLoopPolicy on Linux.

    Must subclass AbstractEventLoopPolicy — set_event_loop_policy
    rejects anything else.
    """

    def get_event_loop(self):
        raise NotImplementedError

    def set_event_loop(self, loop):
        pass

    def new_event_loop(self):
        raise NotImplementedError


class _FakeProactorLoop:
    """Stand-in for asyncio.ProactorEventLoop on Linux."""


def test_helper_is_noop_off_windows(monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    before = asyncio.get_event_loop_policy()
    ensure_windows_proactor_loop()
    assert asyncio.get_event_loop_policy() is before


def test_helper_sets_proactor_policy_on_win32(monkeypatch):
    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.setattr(asyncio, "WindowsProactorEventLoopPolicy", _FakePolicy, raising=False)
    before = asyncio.get_event_loop_policy()
    try:
        ensure_windows_proactor_loop()
        assert isinstance(asyncio.get_event_loop_policy(), _FakePolicy)
    finally:
        # set_event_loop_policy is deprecated since 3.14 — silence
        # the warning for the restore, like the helper does.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            asyncio.set_event_loop_policy(before)


def test_helper_noop_when_policy_class_missing(monkeypatch):
    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.delattr(asyncio, "WindowsProactorEventLoopPolicy", raising=False)
    before = asyncio.get_event_loop_policy()
    ensure_windows_proactor_loop()
    assert asyncio.get_event_loop_policy() is before


def test_loop_factory_is_selector_off_windows(monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    assert isinstance(windows_proactor_loop_factory(), asyncio.SelectorEventLoop)


def test_loop_factory_is_proactor_on_win32(monkeypatch):
    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.setattr(asyncio, "ProactorEventLoop", _FakeProactorLoop, raising=False)
    # uvicorn calls the factory with use_subprocess=True when
    # --reload (or multiple workers) is on, and with False
    # otherwise; both must answer Proactor — uvicorn's own asyncio
    # factory answers Selector when use_subprocess is True, which
    # is exactly how the first fix (policy-only) failed on Alan's
    # machine. The factory is also called with no arguments at all
    # (asyncio.Runner), so the parameter must default.
    # The return value must be an *instance*, not the loop class:
    # asyncio.Runner calls the factory once and uses the return
    # value AS the loop, so returning the class would crash at
    # startup (proven by a Runner smoke check in the VM).
    assert isinstance(windows_proactor_loop_factory(), _FakeProactorLoop)
    assert isinstance(windows_proactor_loop_factory(use_subprocess=False), _FakeProactorLoop)
    assert isinstance(windows_proactor_loop_factory(use_subprocess=True), _FakeProactorLoop)
