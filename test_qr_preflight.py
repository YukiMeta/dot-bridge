import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from qr_preflight import probe, ProbeFailure


class QrPreflightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = Path(self.tmp.name)
        (self.source / ".venv/bin").mkdir(parents=True)
        (self.source / ".venv/bin/python").touch()
        self.calls = []
        self.states = []

    def runner(self, command, **kwargs):
        self.assertTrue(kwargs["capture_output"])
        self.assertEqual(kwargs["timeout"], 45)
        self.assertEqual(set(kwargs["env"]), {"PATH","HOME","TMPDIR","XDG_CONFIG_HOME",
                                              "XDG_DATA_HOME","PYTHONNOUSERSITE","PYTHONDONTWRITEBYTECODE"})
        state = Path(command[command.index("--state-dir")+1])
        self.states.append(state)
        self.assertEqual(state.stat().st_mode & 0o777, 0o700)
        self.assertFalse("login-poll" in command or "resume" in command)
        if "--output" in command:
            output = Path(command[command.index("--output")+1])
            output.write_bytes(b"\x89PNG\r\n\x1a\nfixture")
            output.chmod(0o600)
            self.calls.append("render")
        else:
            self.calls.append(command[-1])
        return subprocess.CompletedProcess(command,0,json.dumps({"bound":False,"enabled":False,"status":"wait"}),"")

    def test_one_request_render_no_bind_and_cleanup(self):
        value = probe(self.source, self.runner)
        self.assertEqual(self.calls, ["status","login-start","render","status"])
        self.assertTrue(value["state_removed"])
        self.assertFalse(value["scanned"])
        self.assertTrue(all(not p.exists() for p in self.states))

    def test_failure_redacts_server_body_and_does_not_retry(self):
        def fail(command, **kwargs):
            if command[-1] == "login-start":
                self.states.append(Path(command[command.index("--state-dir")+1]))
                self.calls.append("login-start")
                return subprocess.CompletedProcess(command,2,"private fixture",json.dumps({"error":"private challenge text"}))
            return self.runner(command, **kwargs)
        with self.assertRaisesRegex(ProbeFailure, "^login_start:operation_failed$"):
            probe(self.source, fail)
        self.assertEqual(self.calls, ["status","login-start"])
        self.assertTrue(all(not p.exists() for p in self.states))

    def test_wrong_state_never_requests_qr(self):
        def fail(command, **kwargs):
            self.calls.append(command[-1])
            return subprocess.CompletedProcess(command,0,'{"bound":true,"enabled":false}',"")
        with self.assertRaisesRegex(ProbeFailure, "fresh_state:not_unbound"):
            probe(self.source, fail)
        self.assertEqual(self.calls, ["status"])

    def test_dns_rejection_reported_without_server_detail(self):
        def fail(command, **kwargs):
            if command[-1] == "login-start":
                return subprocess.CompletedProcess(command,2,"none",'{"error":"dns_rejected","details":"private fixture"}')
            return self.runner(command, **kwargs)
        with self.assertRaisesRegex(ProbeFailure, "^login_start:dns_rejected$"):
            probe(self.source, fail)


if __name__ == "__main__":
    unittest.main()
