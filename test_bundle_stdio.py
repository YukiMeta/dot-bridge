"""Actual generated MCP stdio program: requires OS user socket support, no binding."""
import json
import os
from pathlib import Path
import select
import shlex
import subprocess
import tempfile
import unittest
from install_bundle import prepare_bundle


@unittest.skipUnless(os.environ.get('BUNDLE_STDIO_TEST')=='1','requires real OS user socket support')
class BundleStdioTests(unittest.TestCase):
    def test_generated_command_discovery_and_unbound_status(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve(); source=os.environ['MACOS_UPSTREAM_SOURCE']
            executable=root/'fixture-tunnel';executable.write_text('#!/bin/sh\nexit 0\n');executable.chmod(0o700)
            key=root/'key';key.write_text('fixture-no-network-not-a-key');key.chmod(0o600)
            out=prepare_bundle(root/'config',root/'state',root/'vault',root/'bin',root/'services',source,executable,'tunnel_'+'0'*32,key,'Linux')
            profile=Path(out['tunnel_config']).read_text()
            cmd=shlex.split(json.loads(next(line.split('command: ',1)[1] for line in profile.splitlines() if line.strip().startswith('command:'))))
            with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0) as proc:
                def request(n,method,params):
                    proc.stdin.write((json.dumps(dict(jsonrpc='2.0',id=n,method=method,params=params))+'\n').encode())
                    import time
                    end=time.monotonic()+12; data=bytearray()
                    while time.monotonic()<end:
                        if not select.select([proc.stdout],[],[],max(0,end-time.monotonic()))[0]:break
                        b=proc.stdout.read(1)
                        if not b:break
                        if b==b'\n':
                            value=json.loads(data.decode());data.clear()
                            if value.get('id')==n:return value
                        else:data.extend(b)
                    detail=proc.stderr.read(500).decode(errors='replace') if proc.poll() is not None else ''
                    self.fail(f'No MCP response: {method}; exit={proc.poll()}, detail={detail}')
                try:
                    d=request(1,'server/discover',{})['result']
                    self.assertIn('events',d['capabilities'])
                    names={tool['name'] for tool in request(2,'tools/list',{})['result']['tools']}
                    self.assertEqual(len(names),24);self.assertEqual(len(names),out['expected_tools']);self.assertIn('vault_return',names);self.assertIn('vault_preview',names);self.assertIn('vault_trash',names);self.assertIn('vault_restore',names);self.assertIn('vault_video_frame',names);self.assertIn('vault_export',names);self.assertIn('vault_note_save',names);self.assertIn('vault_note_search',names);self.assertIn('vault_note_set_state',names);self.assertIn('vault_read_text',names)
                    r=request(3,'tools/call',{'name':'get_weixin_status','arguments':{}})['result']['structuredContent']
                    self.assertFalse(r['bound'])
                finally:
                    if proc.poll() is None:
                        proc.terminate()
                        try:proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)

if __name__=='__main__':unittest.main()
