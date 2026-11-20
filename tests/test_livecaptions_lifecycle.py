"""Stop->start lifecycle of the Live Captions process (restart bug fix).

The reported failure: after Parar, the next Grabar produced nothing. The
surviving LiveCaptions.exe process may keep running with no usable UIA window
(packaged app background process), and the second watcher then exits 1 while
the app keeps trusting the surviving pid. launch_livecaptions() must probe the
pinned pid's window before reusing it, kill the stale process when the probe
fails, and launch a fresh instance instead.
"""

import unittest


class LaunchLivecaptionsProbeTests(unittest.TestCase):
    """launch_livecaptions() trusts the window, not just the process."""

    def _patch(self, dotted_name, value):
        import transcriptor_core

        # Dotted names walk attributes: 'subprocess.Popen' ->
        # transcriptor_core.subprocess.Popen (the module is shared, so the
        # restore must go through the same attribute chain).
        parts = dotted_name.split(".")
        owner = transcriptor_core
        for part in parts[:-1]:
            owner = getattr(owner, part)
        leaf = parts[-1]
        original = getattr(owner, leaf)
        setattr(owner, leaf, value)
        self._restores.append((owner, leaf, original))

    def setUp(self) -> None:
        import transcriptor_core

        self._restores = []
        self.popen_cmds: list[list] = []
        self.run_cmds: list[list] = []

        class FakeProc:
            stdout = []
            poll = lambda self: 0  # noqa: E731
            wait = lambda self, timeout=None: 0  # noqa: E731

        self._patch("subprocess.Popen",
                    lambda cmd, *a, **k: (self.popen_cmds.append(cmd),
                                          FakeProc())[1])
        import subprocess

        def fake_run(cmd, *args, **kwargs):
            self.run_cmds.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        self._patch("subprocess.run", fake_run)
        # Keep the launch loop fast and deterministic.
        self._patch("time.sleep", lambda s: None)

    def tearDown(self) -> None:
        for module, name, original in reversed(self._restores):
            setattr(module, name, original)

    def test_healthy_surviving_pid_is_reused_without_relaunch(self):
        import transcriptor_core

        self._patch("livecaptions_running", lambda *a, **k: 1234)
        self._patch("captions_window_alive", lambda pid, **k: True)

        pid = transcriptor_core.launch_livecaptions()

        self.assertEqual(pid, 1234)
        self.assertEqual(self.popen_cmds, [])
        self.assertEqual(self.run_cmds, [])

    def test_surviving_pid_with_dead_window_is_killed_and_relaunched(self):
        import transcriptor_core

        pids = [1234, 5678]  # stale instance, then the fresh launch

        def fake_running(*args, **kwargs):
            return pids.pop(0)

        probes = [False]  # the stale instance fails the window probe

        def fake_probe(pid, **kwargs):
            return probes.pop(0)

        self._patch("livecaptions_running", fake_running)
        self._patch("captions_window_alive", fake_probe)

        pid = transcriptor_core.launch_livecaptions()

        self.assertEqual(pid, 5678)
        taskkills = [cmd for cmd in self.run_cmds
                     if "taskkill" in [str(part).lower() for part in cmd]]
        self.assertEqual(len(taskkills), 1)
        self.assertIn("/PID", taskkills[0])
        self.assertIn("1234", [str(part) for part in taskkills[0]])
        self.assertEqual(len(self.popen_cmds), 1)
        self.assertIn("LiveCaptions.exe", self.popen_cmds[0][-1])

    def test_no_process_launches_a_fresh_instance_without_probe(self):
        import transcriptor_core

        self._patch("livecaptions_running", lambda *a, **k: 0)
        self._patch("captions_window_alive",
                    lambda pid, **k: self.fail("probe must not run"))

        pid = transcriptor_core.launch_livecaptions(timeout_s=0.5)

        self.assertIsNone(pid)  # fake Popen raises nothing; pid never appears
        self.assertEqual(self.run_cmds, [])
        self.assertEqual(len(self.popen_cmds), 1)


class CaptionsWindowAliveProbeTests(unittest.TestCase):
    """captions_window_alive() reads the watcher Dump exit code."""

    def _patch_run(self, returncode: int):
        import subprocess
        import transcriptor_core

        original = transcriptor_core.subprocess.run

        def fake_run(cmd, *args, **kwargs):
            return subprocess.CompletedProcess(cmd, returncode, "", "")

        transcriptor_core.subprocess.run = fake_run
        self.addCleanup(setattr, transcriptor_core.subprocess, "run", original)

    def test_exit_zero_means_alive(self):
        import transcriptor_core

        self._patch_run(0)
        self.assertTrue(transcriptor_core.captions_window_alive(1234))

    def test_nonzero_exit_means_dead_window(self):
        import transcriptor_core

        self._patch_run(1)
        self.assertFalse(transcriptor_core.captions_window_alive(1234))

    def test_command_pins_the_pid(self):
        import transcriptor_core

        recorded: dict[str, object] = {}

        def fake_run(cmd, *args, **kwargs):
            recorded["cmd"] = cmd
            return transcriptor_core.subprocess.CompletedProcess(cmd, 0, "", "")

        original = transcriptor_core.subprocess.run
        transcriptor_core.subprocess.run = fake_run
        try:
            transcriptor_core.captions_window_alive(1234)
        finally:
            transcriptor_core.subprocess.run = original

        cmd = [str(part) for part in recorded["cmd"]]
        self.assertIn("-Dump", cmd)
        self.assertIn("-CaptionsPid", cmd)
        self.assertEqual(cmd[cmd.index("-CaptionsPid") + 1], "1234")


if __name__ == "__main__":
    unittest.main()
