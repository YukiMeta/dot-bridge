import json
import os
from pathlib import Path
import plistlib
import shlex
import tempfile
import unittest

from install_bundle import prepare_bundle, NAME, LABEL

SOURCE=os.environ.get('MACOS_UPSTREAM_SOURCE')


@unittest.skipUnless(SOURCE,"requires reviewed pinned upstream environment")
class BundleInstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name).resolve()
        self.tunnel=self.root/'tunnel-client'
        self.tunnel.write_text('#!/bin/sh\nexit 0\n');self.tunnel.chmod(0o700)
        self.key=self.root/'key'
        self.key.write_text('fixture-only-not-a-real-key');self.key.chmod(0o600)
        self.args=dict(config_dir=self.root/'config',state_dir=self.root/'state',vault_dir=self.root/'vault',bin_dir=self.root/'bin',service_dir=self.root/'services',source_dir=SOURCE,tunnel_bin=self.tunnel,tunnel_id='tunnel_'+'0'*32,key_file=self.key,host_os='Linux')

    def tearDown(self):self.tmp.cleanup()

    def check_profile(self,out):
        profile=Path(out['tunnel_config']).read_text()
        self.assertEqual(profile.count('channel: main'),1)
        self.assertNotIn(self.key.read_text(),profile)
        command=shlex.split(json.loads(next(line.split('command: ',1)[1] for line in profile.splitlines() if line.strip().startswith('command:'))))
        self.assertTrue(command[2].endswith('vault_runtime.py'))
        self.assertIn('--enable-vault',command)
        self.assertEqual(command[command.index('--vault-dir')+1],str(self.root/'vault'))
        self.assertEqual(command[command.index('--config')+1],str(self.root/'config/bridge.json'))
        self.assertEqual(out['expected_tools'],24)
        self.assertFalse(out['started']);self.assertFalse(out['bound'])
        self.assertEqual(json.loads(Path(out['bridge_config']).read_text())['callback_hosts'],[])
        for filename in ['bridge_config','tunnel_config','service']:
            self.assertEqual(Path(out[filename]).stat().st_mode & 0o777,0o600)
        for dirname in ['vault','state','config']:
            self.assertEqual((self.root/dirname).stat().st_mode & 0o777,0o700)

    def test_linux_generates_one_channel_and_service(self):
        out=prepare_bundle(**self.args)
        self.check_profile(out)
        self.assertTrue(Path(out['service']).name==NAME+'.service')
        self.assertIn('NoNewPrivileges=true',Path(out['service']).read_text())
        self.assertIn('PrivateTmp=true',Path(out['service']).read_text())

    def test_macos_generates_one_channel_no_autostart_default(self):
        out=prepare_bundle(**dict(self.args,host_os='Darwin'))
        self.check_profile(out)
        plist=plistlib.loads(Path(out['service']).read_bytes())
        self.assertEqual(plist['Label'],LABEL)
        self.assertFalse(plist['RunAtLoad'])
        self.assertEqual(plist['ProgramArguments'][-1],out['tunnel_config'])

    def test_existing_state_is_never_reused(self):
        state=self.root/'state';state.mkdir(mode=0o700)
        marker=state/'existing';marker.write_text('preserve')
        with self.assertRaisesRegex(ValueError,'existing_state'): prepare_bundle(**self.args)
        self.assertEqual(marker.read_text(),'preserve')
        self.assertFalse((self.root/'config').exists())

    def test_existing_config_not_overwritten(self):
        config=self.root/'config';config.mkdir(mode=0o700);profile=config/'tunnel.yaml';profile.write_text('preserve')
        with self.assertRaisesRegex(ValueError,'target_exists'):prepare_bundle(**self.args)
        self.assertEqual(profile.read_text(),'preserve')

    def test_reject_overlap_and_symlink(self):
        with self.assertRaisesRegex(ValueError,'conflicting_directories'):prepare_bundle(**dict(self.args,vault_dir=self.root/'state/vault'))
        (self.root/'vault').symlink_to(self.root/'key')
        with self.assertRaisesRegex(ValueError,'existing_state_or_archive'):prepare_bundle(**self.args)

    def test_reject_insecure_key(self):
        self.key.chmod(0o644)
        with self.assertRaisesRegex(ValueError,'unsafe_key_file'):prepare_bundle(**self.args)
        self.assertFalse((self.root/'state').exists())

    def test_reject_unsafe_proxy(self):
        with self.assertRaisesRegex(ValueError,'invalid_proxy'):prepare_bundle(**dict(self.args,callback_proxy='http://other.example:1234'))
        self.assertFalse((self.root/'state').exists())

    def test_check_only_fresh_bundle_linux_and_mac(self):
        for host in ("Linux","Darwin"):
            with self.subTest(host=host):
                base=self.root/host
                args=dict(self.args,host_os=host,config_dir=base/"config",state_dir=base/"state",vault_dir=base/"vault",
                          bin_dir=base/"bin",service_dir=base/"services")
                base.mkdir()
                out=prepare_bundle(**args)
                before={name:Path(out[name]).read_bytes() for name in ("wrapper","bridge_config","tunnel_config","service")}
                report=prepare_bundle(**args,check_only=True)
                self.assertTrue(report["ready_for_start"])
                self.assertEqual(report["expected_tools"],out["expected_tools"])
                self.assertFalse(report["live_connection_verified"])
                self.assertNotIn(str(self.root),json.dumps(report))
                self.assertEqual(before,{name:Path(out[name]).read_bytes() for name in before})

    def test_check_only_refuses_modified_profile_or_nonempty_state(self):
        out=prepare_bundle(**self.args)
        profile=Path(out["tunnel_config"])
        profile.write_text("unexpected command")
        marker=self.root/"state"/"existing"
        marker.write_text("do not read or change")
        report=prepare_bundle(**self.args,check_only=True)
        self.assertFalse(report["ready_for_start"])
        self.assertFalse(report["checks"]["tunnel_profile"])
        self.assertFalse(report["checks"]["empty_state"])
        self.assertEqual(profile.read_text(),"unexpected command")
        self.assertEqual(marker.read_text(),"do not read or change")

    def test_check_only_missing_key_or_symlink_is_not_ready(self):
        out=prepare_bundle(**self.args)
        self.key.unlink()
        report=prepare_bundle(**self.args,check_only=True)
        self.assertFalse(report["ready_for_start"])
        self.assertFalse(report["checks"]["key_ready"])
        service=Path(out["service"])
        original=self.root/"service-copy"
        service.rename(original)
        service.symlink_to(original)
        report=prepare_bundle(**self.args,check_only=True)
        self.assertFalse(report["checks"]["service"])
        self.assertTrue(service.is_symlink())

    def test_check_only_before_install_does_not_create_anything(self):
        report=prepare_bundle(**self.args,check_only=True)
        self.assertFalse(report["ready_for_start"])
        self.assertFalse(report["checks"]["empty_state"])
        self.assertFalse(report["checks"]["wrapper"])
        for key in ("config_dir","state_dir","vault_dir","bin_dir","service_dir"):
            self.assertFalse(self.args[key].exists())

if __name__=='__main__':unittest.main()
