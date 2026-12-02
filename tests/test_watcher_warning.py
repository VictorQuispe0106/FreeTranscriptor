"""The watcher warns when Live Captions receives no captions for a long stretch
(window alive, buffer empty): the app must surface it, never transcribe it."""

import transcriptor_core


class FakeProc:
    def __init__(self, lines):
        self.stdout = iter(lines)
        self._code = 0

    def wait(self):
        return self._code


def _run(lines):
    """Pump `lines` through a WatcherSession wired to test doubles."""
    seen = {"lines": [], "status": [], "warning": []}
    session = transcriptor_core.WatcherSession(
        on_line=lambda text: seen["lines"].append(text),
        on_status=lambda s: seen["status"].append(s),
        on_error=lambda m: seen.setdefault("error", []).append(m),
        on_warning=lambda seconds: seen["warning"].append(seconds),
    )
    session.proc = FakeProc(lines)
    session._pump()
    return seen


def test_warn_line_reaches_on_warning_and_never_on_line():
    seen = _run(["warn : silent 60s", "- **[09:00:00]** hola"])
    assert seen["warning"] == [60]
    assert seen["lines"] == ["hola"]


def test_warn_line_without_seconds_maps_to_zero():
    seen = _run(["warn : unknown shape"])
    assert seen["warning"] == [0]
    assert seen["lines"] == []


def test_on_warning_is_optional():
    session = transcriptor_core.WatcherSession(
        on_line=lambda text: None,
        on_status=lambda s: None,
        on_error=lambda m: None,
    )
    session.proc = FakeProc(["warn : silent 60s"])
    session._pump()  # must not raise
