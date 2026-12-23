"""Real pinned Store + SDK tests, no network, credentials, or phone claim."""
import hashlib
import io
import os
from pathlib import Path
import tempfile
import unittest

from vault_runtime import Vault, adapter_class

try:
    from wechat_dot_bridge.store import Store
    from wechat_dot_bridge.events import Events
    from wechat_dot_bridge.mcp import MCPServer
    from PIL import Image
    HAS_UPSTREAM = True
except ImportError:
    HAS_UPSTREAM = False


@unittest.skipUnless(HAS_UPSTREAM, "run in the pinned upstream runtime environment")
class VaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = Store(self.root / "bridge")
        self.store.import_binding(dict(id="test-account", owner="test-owner", token="fixture-only", base_url="https://ilinkai.weixin.qq.com"))
        self.store.set_enabled(True)
        self.vault = Vault(self.root / "vault")
        self.bridge = MCPServer(self.store, Events(self.store))
        self.adapter = adapter_class(self.vault)(self.bridge)
        picture = io.BytesIO()
        Image.new("RGB", (20, 30), "blue").save(picture, "PNG")
        self.picture = picture.getvalue()
        self.clock = 1800000000
        self.store.clock = lambda: self.clock

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def inbound(self, source="1", text="图", media=True):
        message = dict(source_id=source, peer="test-owner", text=text, created_at=self.clock, context_token="fixture-context")
        if media:
            message["attachments"] = [{"kind": "image", "name": "blue.png"}]
        self.store.ingest("test-account", [message], source)
        row = self.store.db.execute("SELECT id FROM messages WHERE source_id=?", (source,)).fetchone()
        mid = row["id"]
        if not media:
            return mid
        aid = self.store.attachment_metadata(mid)[0]["attachment_id"]
        self.store.finish_attachment(aid, self.picture)
        return mid, aid

    def request(self, method, params=None):
        return self.adapter.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})

    def call(self, name, **args):
        return self.request("tools/call", {"name": name, "arguments": args})["result"]

    def save(self):
        mid, aid = self.inbound()
        value = self.call("vault_save", message_id=mid, attachment_id=aid, tags=["蓝色沙发", "家居"])
        self.assertFalse(value["isError"], value)
        return mid, aid, value["structuredContent"]

    def test_one_connector_advertises_original_tools_and_events(self):
        tools = {t["name"] for t in self.request("tools/list")["result"]["tools"]}
        self.assertEqual(len(tools), 15)
        self.assertIn("read_weixin_message", tools)
        self.assertIn("vault_search", tools)
        self.assertIn("events", self.request("server/discover")["result"]["capabilities"])
        self.assertTrue(self.call("get_weixin_status")["structuredContent"]["bound"])

    def test_no_archive_until_explicit_save(self):
        self.inbound()
        self.assertEqual(self.call("vault_status")["structuredContent"]["files"], 0)

    def test_save_search_after_cache_expiry_restart_exact_file_return(self):
        mid, aid, saved = self.save()
        self.assertEqual(saved["sha256"], hashlib.sha256(self.picture).hexdigest())
        self.assertEqual(self.call("vault_save", message_id=mid, attachment_id=aid)["structuredContent"], saved)
        self.store.queue_reply(mid, "saved")
        self.clock += 8 * 86400
        self.assertEqual(self.store.cleanup_media(), 1)
        self.assertEqual(self.store.attachment_metadata(mid)[0]["status"], "expired")
        # Reopen both persisted stores, preserving only what is actually on disk.
        self.store.close()
        self.store = Store(self.root / "bridge", clock=lambda: self.clock)
        self.vault = Vault(self.root / "vault")
        self.bridge = MCPServer(self.store, Events(self.store))
        self.adapter = adapter_class(self.vault)(self.bridge)
        result = self.call("vault_search", query="蓝色", from_date=saved["date_utc"], to_date=saved["date_utc"])
        self.assertEqual(result["structuredContent"]["items"], [saved])
        self.assertEqual(self.call("vault_search", query="红色")["structuredContent"]["items"], [])
        request = self.inbound("2", "上周那张图", media=False)
        work = self.call("read_weixin_message", message_id=request)["structuredContent"]["processing"]
        reply = self.call("vault_return", message_id=request, vault_id=saved["vault_id"], processing_id=work["processing_id"], revision=work["revision"], reply_key="archive-result")
        self.assertFalse(reply["isError"], reply)
        self.assertEqual(reply["structuredContent"]["status"], "queued")
        self.assertEqual(self.call("vault_return", message_id=request, vault_id=saved["vault_id"], processing_id=work["processing_id"], revision=work["revision"], reply_key="archive-result")["structuredContent"], reply["structuredContent"])
        row = self.store.db.execute("SELECT attachment_id FROM replies WHERE message_id=?", (request,)).fetchone()
        attachment = self.store.read_attachment(row["attachment_id"])
        self.assertEqual(attachment["kind"], "file")
        self.assertEqual(attachment["data"], self.picture)

    def test_owner_scope_and_wrong_attachment(self):
        mid, aid, saved = self.save()
        other = self.inbound("2", "other", media=False)
        self.assertTrue(self.call("vault_save", message_id=other, attachment_id=aid)["isError"])
        foreign = self.vault.scope({"id":"test-account", "owner":"different"})
        self.assertEqual(self.vault.search(foreign, query="蓝色")["items"], [])
        with self.assertRaises(Exception): self.vault.read(foreign, saved["vault_id"])

    def test_invalid_query_and_path_arguments_rejected(self):
        self.assertTrue(self.call("vault_search")["isError"])
        self.assertTrue(self.call("vault_search", from_date="2026-02-31")["isError"])
        bad = self.request("tools/call", {"name":"vault_search", "arguments":{"path":"/etc/passwd"}})
        self.assertTrue("error" in bad or bad.get("result",{}).get("isError"))

    def test_integrity_fail_closed(self):
        _, _, saved = self.save()
        scope = self.vault.scope(self.store.get_binding())
        path = self.vault.blob(scope, saved["date_utc"], saved["sha256"])
        path.write_bytes(b"corrupt")
        with self.assertRaises(Exception): self.vault.read(scope, saved["vault_id"])

    def test_symlink_is_rejected(self):
        dest = self.root / "alias"
        dest.symlink_to(self.root / "vault", target_is_directory=True)
        with self.assertRaises(Exception): Vault(dest)

    def test_private_file_and_quota(self):
        _, _, saved = self.save()
        scope = self.vault.scope(self.store.get_binding())
        path = self.vault.blob(scope, saved["date_utc"], saved["sha256"])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.vault.quota = 1
        mid, aid = self.inbound("2")
        self.assertTrue(self.call("vault_save", message_id=mid, attachment_id=aid)["isError"])

if __name__ == "__main__": unittest.main()
