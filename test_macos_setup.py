"""macOS installer generation and service lifecycle fixtures; no real launchd services."""
import json
import os
from pathlib import Path
import plistlib
import stat
import subprocess
import tempfile
import unittest

from install_macos import prepare_macos

ROOT = Path(__file__).resolve().parent
SOURCE = os.environ.get("MACOS_UPSTREAM_SOURCE")


@unittest.skipUnless(SOURCE, "set MACOS_UPSTREAM_SOURCE to tested pinned checkout")
class InstallerTests(unittest.TestCase):
    def setUp(self):
        # On macOS /var is a symlink; use the resolved temp path.
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.tunnel = self.base / "fixture-tunnel"
        self.tunnel.write_text("#!/bin/sh\nexit 0\n")
        self.tunnel.chmod(0o700)
        self.config = self.base / "config"
        self.state = self.base / "state"
        self.key = self.config / "fixture.key"
        self.bin = self.base / "bin"
        self.plist = self.base / "LaunchAgents"
        self.args = dict(config_dir=self.config, state_dir=self.state, bin_dir=self.bin,
                         plist_dir=self.plist, source_dir=Path(SOURCE).resolve(),
                         tunnel_bin=self.tunnel, tunnel_id="tunnel_"+"a"*32,
                         key_file=self.key)

    def test_safe_config_generation_without_launch(self):
        result = prepare_macos(**self.args, callback_proxy="http://127.0.0.1:7890", callback_dns="google")
        self.assertFalse(result["loaded"])
        self.assertFalse(result["started"])
        self.assertFalse(result["key_ready"])
        self.assertFalse(self.key.exists())
        config = json.loads((self.config / "bridge.json").read_text())
        self.assertEqual(config["callback_hosts"], [])
        self.assertEqual(config["callback_dns"], "google")
        self.assertEqual(config["callback_proxy"], "http://127.0.0.1:7890")
        plist = plistlib.loads(Path(result["plist"]).read_bytes())
        self.assertEqual(plist["ProgramArguments"][0], str(self.tunnel))
        self.assertFalse(plist["RunAtLoad"])
        self.assertEqual(plist["Umask"], 0o077)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.config / "tunnel.yaml").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(Path(result["plist"]).stat().st_mode), 0o600)

    def test_login_autostart_opt_in(self):
        result = prepare_macos(**self.args, run_at_login=True)
        self.assertTrue(plistlib.loads(Path(result["plist"]).read_bytes())["RunAtLoad"])
        self.assertFalse(result["loaded"])

    def test_refuses_existing_wrapper_and_does_not_reuse(self):
        self.bin.mkdir(mode=0o700)
        wrapper = self.bin / "wechat-dot-bridge"
        wrapper.write_text("fixture existing")
        with self.assertRaisesRegex(ValueError, "target_exists"):
            prepare_macos(**self.args)
        self.assertEqual(wrapper.read_text(), "fixture existing")
        self.assertFalse(self.config.exists())

    def test_refuses_symlink_and_preserves_target(self):
        self.config.mkdir(mode=0o700)
        destination = self.base / "other"
        destination.write_text("fixture private")
        (self.config / "bridge.json").symlink_to(destination)
        with self.assertRaisesRegex(ValueError, "target_exists"):
            prepare_macos(**self.args)
        self.assertEqual(destination.read_text(), "fixture private")

    def test_disallow_external_proxy(self):
        with self.assertRaisesRegex(ValueError, "invalid_proxy"):
            prepare_macos(**self.args, callback_proxy="http://10.1.2.3:7890")
        self.assertFalse(self.config.exists())

    def test_key_permissions_and_no_literal_secret_in_config(self):
        self.config.mkdir(mode=0o700)
        value = "fixture-only-not-a-real-secret"
        self.key.write_text(value)
        self.key.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "unsafe_key_file"):
            prepare_macos(**self.args)
        self.key.chmod(0o600)
        result = prepare_macos(**self.args)
        self.assertTrue(result["key_ready"])
        self.assertNotIn(value, (self.config / "tunnel.yaml").read_text())

    def test_rollback_reinstall_denied(self):
        prepare_macos(**self.args)
        old = (self.config / "tunnel.yaml").read_bytes()
        with self.assertRaisesRegex(ValueError, "target_exists"):
            prepare_macos(**self.args)
        self.assertEqual((self.config / "tunnel.yaml").read_bytes(), old)


class ServiceFixtureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.log = self.base / "command.log"
        self.loaded = self.base / "loaded"
        self.source = self.base / "source"
        (self.source / ".venv/bin").mkdir(parents=True)
        self.fake("uname", "#!/bin/sh\nprintf 'Darwin\\n'\n")
        self.fake("launchctl", """#!/bin/sh
printf '%s\\n' "$*" >> "$FIXTURE_LOG"
case "$1" in
print) [ -f "$FIXTURE_LOADED" ] || exit 1; echo 'state = running';;
bootstrap) touch "$FIXTURE_LOADED";;
kickstart) [ -f "$FIXTURE_LOADED" ] || exit 2;;
bootout) [ -f "$FIXTURE_LOADED" ] || exit 2; rm "$FIXTURE_LOADED";;
*) exit 3;;
esac
""")
        py = self.source / ".venv/bin/python"
        py.write_text('#!/bin/sh\necho "{}"\nexit "${FIXTURE_STATUS:-0}"\n')
        py.chmod(0o700)
        self.env = dict(os.environ, PATH=str(self.bin)+":"+os.environ["PATH"], HOME=str(self.base),
                        FIXTURE_LOG=str(self.log), FIXTURE_LOADED=str(self.loaded),
                        BRIDGE_SOURCE_DIR=str(self.source))

    def fake(self, name, content):
        p = self.bin / name
        p.write_text(content)
        p.chmod(0o700)

    def invoke(self, command, status="0"):
        return subprocess.run(["bash", str(ROOT/"macos_service.sh"), command],
                              env=dict(self.env, FIXTURE_STATUS=status),
                              capture_output=True, text=True)

    def test_idempotent_start_never_force_kills(self):
        self.assertEqual(self.invoke("start").returncode, 0)
        self.assertEqual(self.invoke("start").returncode, 0)
        commands = self.log.read_text().splitlines()
        self.assertEqual(sum(x.startswith("bootstrap") for x in commands), 1)
        self.assertFalse(any("kickstart -k" in x for x in commands))
        self.assertFalse(any(x.startswith("bootout") for x in commands))

    def test_status_failure_propagates(self):
        self.assertNotEqual(self.invoke("status").returncode, 0)
        self.assertEqual(self.invoke("start").returncode, 0)
        self.assertNotEqual(self.invoke("status", "3").returncode, 0)
        self.assertEqual(self.invoke("status").returncode, 0)

    def test_stop_and_restart_explicit(self):
        self.assertEqual(self.invoke("start").returncode, 0)
        self.assertEqual(self.invoke("restart").returncode, 0)
        self.assertEqual(self.invoke("stop").returncode, 0)
        self.assertFalse(self.loaded.exists())
        self.assertEqual(self.invoke("stop").returncode, 0)


if __name__ == "__main__":
    unittest.main()
