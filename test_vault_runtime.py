"""Real pinned Store + SDK tests, no network, credentials, or phone claim."""
import base64
from datetime import datetime, timezone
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
        self.assertEqual(len(tools), 24)
        self.assertIn("vault_read_text", tools)
        self.assertIn("vault_note_set_state", tools)
        self.assertIn("vault_note_save", tools)
        self.assertIn("vault_note_search", tools)
        self.assertIn("vault_export", tools)
        self.assertIn("vault_preview", tools)
        self.assertIn("vault_trash", tools)
        self.assertIn("vault_restore", tools)
        self.assertIn("vault_video_frame", tools)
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

    def test_local_date_crosses_utc_midnight(self):
        self.clock = datetime(2026,12,22,17,30,tzinfo=timezone.utc).timestamp()
        _, _, saved = self.save()
        hg = self.call("vault_search", from_date="2026-12-23", to_date="2026-12-23", time_zone="Asia/Hong_Kong")["structuredContent"]
        self.assertEqual(hg["items"][0]["vault_id"], saved["vault_id"])
        self.assertEqual(hg["items"][0]["date_local"], "2026-12-23")
        self.assertEqual(hg["items"][0]["date_utc"], "2026-12-22")
        self.assertEqual(self.call("vault_search", from_date="2026-12-23", to_date="2026-12-23")["structuredContent"]["items"], [])
        self.assertTrue(self.call("vault_search", kind="image", time_zone="Invalid/Zone")["isError"])

    def test_dst_search_uses_local_midnight_boundaries(self):
        # New York spring DST day lasts 23 hours: midnight EST to midnight EDT.
        self.clock = datetime(2026,3,9,3,59,tzinfo=timezone.utc).timestamp()
        _, _, saved = self.save()
        self.clock += 60
        mid, aid = self.inbound("2")
        self.call("vault_save", message_id=mid, attachment_id=aid)
        result = self.call("vault_search", from_date="2026-03-08", to_date="2026-03-08", time_zone="America/New_York")["structuredContent"]
        self.assertEqual([item["vault_id"] for item in result["items"]], [saved["vault_id"]])

    def test_legacy_date_migration_preserves_unknown_timestamp(self):
        self.clock = datetime(2026,12,22,17,30,tzinfo=timezone.utc).timestamp()
        _, _, saved = self.save()
        with self.vault.db() as db:
            db.execute("ALTER TABLE items DROP COLUMN created_at")
        self.vault = Vault(self.root / "vault")
        self.adapter = adapter_class(self.vault)(self.bridge)
        local_result = self.call("vault_search", from_date="2026-12-23", to_date="2026-12-23", time_zone="Asia/Hong_Kong")["structuredContent"]
        self.assertEqual(local_result["items"][0]["vault_id"], saved["vault_id"])
        self.assertEqual(local_result["items"][0]["date_precision"], "day")
        self.assertNotIn("date_local", local_result["items"][0])
        self.assertNotIn("created_at_utc", local_result["items"][0])
        scope = self.vault.scope(self.store.get_binding())
        self.assertEqual(self.vault.read(scope, saved["vault_id"])[1], self.picture)

    def test_preview_is_bounded_read_only_and_owner_scoped(self):
        _, _, saved = self.save()
        result = self.call("vault_preview", vault_id=saved["vault_id"])
        self.assertFalse(result["isError"], result)
        images = [item for item in result["content"] if item["type"] == "image"]
        self.assertEqual(len(images), 1)
        data = base64.b64decode(images[0]["data"])
        self.assertLessEqual(len(data), 1024**2)
        with Image.open(io.BytesIO(data)) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertLessEqual(max(image.size), 1600)
        scope = self.vault.scope(self.store.get_binding())
        self.assertEqual(self.vault.read(scope, saved["vault_id"])[1], self.picture)
        with self.assertRaises(Exception): self.vault.preview("a"*64, saved["vault_id"])
        self.assertTrue(self.call("vault_preview", vault_id="nonexistent")["isError"])
        file = self.vault.save(scope, "file-fixture", self.clock, "x.txt", "file", b"hello", [])
        self.assertTrue(self.call("vault_preview", vault_id=file["vault_id"])["isError"])
        corrupt = self.vault.save(scope, "bad-fixture", self.clock, "x.png", "image", b"not an image", [])
        self.assertTrue(self.call("vault_preview", vault_id=corrupt["vault_id"])["isError"])

    def test_trash_restore_after_restart_exact_original(self):
        mid, aid, saved = self.save()
        vid = saved["vault_id"]
        missing = self.request("tools/call", {"name":"vault_trash", "arguments":{"vault_id":vid,"expected_revision":1}})
        self.assertTrue("error" in missing or missing["result"]["isError"])
        trashed = self.call("vault_trash", vault_id=vid, expected_revision=1, confirmed_by_owner=True)["structuredContent"]
        self.assertEqual(trashed["state"], "trash")
        self.assertEqual(trashed["revision"], 2)
        self.assertEqual(self.call("vault_trash", vault_id=vid, expected_revision=1, confirmed_by_owner=True)["structuredContent"], trashed)
        self.assertEqual(self.call("vault_search", kind="image")["structuredContent"]["items"], [])
        self.assertEqual(self.call("vault_search", state="trash")["structuredContent"]["items"], [trashed])
        self.assertTrue(self.call("vault_preview", vault_id=vid)["isError"])
        self.assertEqual(self.call("vault_save", message_id=mid, attachment_id=aid)["structuredContent"]["state"], "trash")
        request = self.inbound("2", "return", media=False)
        work = self.call("read_weixin_message", message_id=request)["structuredContent"]["processing"]
        result = self.call("vault_return", message_id=request, vault_id=vid, processing_id=work["processing_id"], revision=work["revision"], reply_key="deleted")
        self.assertTrue(result["isError"])
        counts = self.call("vault_status")["structuredContent"]
        self.assertEqual(counts["files"], 0)
        self.assertEqual(counts["trash_files"], 1)
        self.assertEqual(counts["total_bytes"], len(self.picture))
        self.vault = Vault(self.root / "vault")
        self.adapter = adapter_class(self.vault)(self.bridge)
        restored = self.call("vault_restore", vault_id=vid, expected_revision=2, confirmed_by_owner=True)["structuredContent"]
        self.assertEqual(restored["revision"], 3)
        self.assertEqual(restored["state"], "active")
        self.assertTrue(self.call("vault_trash", vault_id=vid, expected_revision=1, confirmed_by_owner=True)["isError"])
        scope = self.vault.scope(self.store.get_binding())
        self.assertEqual(self.vault.read(scope, vid)[1], self.picture)

    def test_trash_is_item_scoped_not_shared_file_or_other_owner(self):
        _, _, one = self.save()
        mid, aid = self.inbound("2")
        two = self.call("vault_save", message_id=mid, attachment_id=aid)["structuredContent"]
        self.call("vault_trash", vault_id=one["vault_id"], expected_revision=1, confirmed_by_owner=True)
        scope = self.vault.scope(self.store.get_binding())
        self.assertEqual(one["sha256"], two["sha256"])
        self.assertEqual(self.vault.read(scope, two["vault_id"])[1], self.picture)
        foreign = self.vault.scope({"id":"test-account", "owner":"different"})
        self.assertEqual(self.vault.search(foreign, state="trash")["items"], [])
        with self.assertRaises(Exception): self.vault.set_trashed(foreign, one["vault_id"], 2, False, True)
        self.vault.quota = len(self.picture)*2
        mid, aid = self.inbound("3")
        self.assertTrue(self.call("vault_save", message_id=mid, attachment_id=aid)["isError"])

    def test_restore_rejects_corrupt_original_and_keeps_trash(self):
        _, _, saved = self.save()
        self.call("vault_trash", vault_id=saved["vault_id"], expected_revision=1, confirmed_by_owner=True)
        scope = self.vault.scope(self.store.get_binding())
        self.vault.blob(scope, saved["date_utc"], saved["sha256"]).write_bytes(b"corrupt")
        self.assertTrue(self.call("vault_restore", vault_id=saved["vault_id"], expected_revision=2, confirmed_by_owner=True)["isError"])
        self.assertEqual(self.call("vault_search", state="trash")["structuredContent"]["items"][0]["revision"], 2)

    def test_migrate_pre_trash_archive(self):
        _, _, saved = self.save()
        with self.vault.db() as db:
            db.execute("ALTER TABLE items DROP COLUMN trashed")
            db.execute("ALTER TABLE items DROP COLUMN revision")
        self.vault = Vault(self.root / "vault")
        self.adapter = adapter_class(self.vault)(self.bridge)
        self.assertEqual(self.call("vault_search", kind="image")["structuredContent"]["items"], [saved])

    def test_local_ffmpeg_frame_enters_real_reply_queue_and_preserves_source(self):
        import subprocess
        from vault_media import ffmpeg_binary
        video = subprocess.run([str(ffmpeg_binary()), "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i", "color=c=blue:s=80x60:d=2", "-c:v", "libx264",
             "-threads", "1", "-pix_fmt", "yuv420p", "-movflags", "frag_keyframe+empty_moov",
             "-f", "mp4", "pipe:1"], capture_output=True, check=True, timeout=10).stdout
        scope = self.vault.scope(self.store.get_binding())
        saved = self.vault.save(scope, "synthetic-video", self.clock, "clip.mp4", "video", video, ["blue"])
        mid = self.inbound("2", "first frame", media=False)
        work = self.call("read_weixin_message", message_id=mid)["structuredContent"]["processing"]
        args = dict(message_id=mid, vault_id=saved["vault_id"], second=1, processing_id=work["processing_id"], revision=work["revision"], reply_key="derived-frame")
        self.assertTrue(self.call("vault_video_frame", **{**args,"revision":work["revision"]+1})["isError"])
        reply = self.call("vault_video_frame", **args)
        self.assertFalse(reply["isError"], reply)
        self.assertEqual(reply["structuredContent"]["status"], "queued")
        row = self.store.db.execute("SELECT attachment_id FROM replies WHERE message_id=?", (mid,)).fetchone()
        derived = self.store.read_attachment(row["attachment_id"])
        self.assertEqual(derived["kind"], "file")
        self.assertEqual(derived["name"], "derived-frame-01s.jpg")
        with Image.open(io.BytesIO(derived["data"])) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertLessEqual(max(image.size), 960)
            r,g,b = image.getpixel((10,10))
            self.assertGreater(b, 200)
            self.assertLess(r, 30)
        self.assertEqual(self.vault.read(scope, saved["vault_id"])[1], video)
        self.assertTrue(self.call("vault_video_frame", **args)["isError"])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM replies WHERE message_id=?", (mid,)).fetchone()[0], 1)

    def test_media_rejects_arbitrary_formats_invalid_times_and_trashed(self):
        from vault_media import extract_frame
        for invalid in (-1, 31, 1.5, True):
            with self.assertRaises(ValueError): extract_frame(b"anything", invalid)
        with self.assertRaises(ValueError): extract_frame(b"#EXTM3U\nhttps://example.invalid/stream", 1)
        with self.assertRaises(ValueError): extract_frame(b"\x00\x00\x00\x14ftypbroken_media", 1)
        _, _, saved = self.save()
        mid = self.inbound("2", "frame", media=False)
        work = self.call("read_weixin_message", message_id=mid)["structuredContent"]["processing"]
        args = dict(message_id=mid, vault_id=saved["vault_id"], second=1, processing_id=work["processing_id"], revision=work["revision"], reply_key="derived")
        self.assertTrue(self.call("vault_video_frame", **args)["isError"])
        scope = self.vault.scope(self.store.get_binding())
        video = self.vault.save(scope, "trash-video", self.clock, "x.mp4", "video", b"fake-video", [])
        self.call("vault_trash", vault_id=video["vault_id"], expected_revision=1, confirmed_by_owner=True)
        self.assertTrue(self.call("vault_video_frame", **{**args,"vault_id":video["vault_id"]})["isError"])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM replies WHERE message_id=?", (mid,)).fetchone()[0], 0)

    def test_export_selected_exact_files_to_owner_queue(self):
        import json, zipfile
        _, _, first = self.save()
        scope = self.vault.scope(self.store.get_binding())
        second = self.vault.save(scope, "selected", self.clock, "../../escape.txt", "file", b"exact second file", ["文档"])
        self.vault.save(scope, "unselected", self.clock, "private.txt", "file", b"unselected", [])
        mid = self.inbound("2", "export these two", media=False)
        work = self.call("read_weixin_message", message_id=mid)["structuredContent"]["processing"]
        args = dict(message_id=mid, items=[{"vault_id": item["vault_id"], "expected_revision": item["revision"]} for item in (first, second)],
                    confirmed_by_owner=True, processing_id=work["processing_id"], revision=work["revision"], reply_key="export")
        reply = self.call("vault_export", **args)
        self.assertFalse(reply["isError"], reply)
        self.assertEqual(reply["structuredContent"]["status"], "queued")
        row = self.store.db.execute("SELECT attachment_id FROM replies WHERE message_id=?", (mid,)).fetchone()
        attachment = self.store.read_attachment(row["attachment_id"])
        self.assertEqual(attachment["name"], "vault-export.zip")
        with zipfile.ZipFile(io.BytesIO(attachment["data"])) as archive:
            self.assertEqual(archive.namelist(), ["files/01.png", "files/02.txt", "manifest.json"])
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual([item["vault_id"] for item in manifest["items"]], [first["vault_id"], second["vault_id"]])
            for expected, meta in zip((self.picture, b"exact second file"), manifest["items"]):
                self.assertEqual(archive.read(meta["entry"]), expected)
                self.assertEqual(hashlib.sha256(expected).hexdigest(), meta["sha256"])
            self.assertEqual(manifest["items"][1]["name"], "../../escape.txt")
        self.assertTrue(self.call("vault_export", **args)["isError"])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM replies WHERE message_id=?", (mid,)).fetchone()[0], 1)
        self.assertEqual(self.vault.read(scope, second["vault_id"])[1], b"exact second file")

    def test_export_rejects_unsafe_selection_and_lease(self):
        _, _, saved = self.save()
        scope = self.vault.scope(self.store.get_binding())
        foreign = self.vault.save("a"*64, "foreign", self.clock, "secret.txt", "file", b"foreign", [])
        selected = {"vault_id": saved["vault_id"], "expected_revision": 1}
        mid = self.inbound("2", "export", media=False)
        work = self.call("read_weixin_message", message_id=mid)["structuredContent"]["processing"]
        args = dict(message_id=mid, items=[selected], confirmed_by_owner=True,
                    processing_id=work["processing_id"], revision=work["revision"], reply_key="export")
        for invalid in (dict(items=[selected, selected]), dict(items=[{"vault_id": foreign["vault_id"], "expected_revision":1}]),
                        dict(items=[{**selected, "expected_revision":2}]), dict(revision=work["revision"]+1)):
            self.assertTrue(self.call("vault_export", **{**args, **invalid})["isError"])
        bad = self.request("tools/call", {"name":"vault_export", "arguments":{**args, "confirmed_by_owner":False}})
        self.assertTrue("error" in bad or bad["result"]["isError"])
        self.call("vault_trash", vault_id=saved["vault_id"], expected_revision=1, confirmed_by_owner=True)
        self.assertTrue(self.call("vault_export", **args)["isError"])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM replies WHERE message_id=?", (mid,)).fetchone()[0], 0)

    def test_export_rejects_corruption_and_over_budget(self):
        _, _, saved = self.save()
        scope = self.vault.scope(self.store.get_binding())
        item = {"vault_id":saved["vault_id"], "expected_revision":1}
        large = self.vault.save(scope, "oversize", self.clock, "large.bin", "file", b"x"*(18*1024**2), [])
        with self.assertRaisesRegex(Exception, "vault_export_too_large"):
            self.vault.export(scope, [item, {"vault_id":large["vault_id"], "expected_revision":1}], True)
        self.vault.blob(scope, saved["date_utc"], saved["sha256"]).write_bytes(b"corrupt")
        with self.assertRaisesRegex(Exception, "vault_integrity_failed"):
            self.vault.export(scope, [item], True)

    def test_note_search_restart_edit_and_revision(self):
        _, _, saved = self.save()
        args = dict(note_id="summary-1", expected_revision=0, title="家居采购", text="蓝色沙发候选",
                    sources=[{"vault_id":saved["vault_id"],"expected_revision":1}], confirmed_by_owner=True)
        note = self.call("vault_note_save", **args)["structuredContent"]
        self.assertEqual(note["revision"], 1)
        self.assertEqual(note["sources"][0]["sha256"], saved["sha256"])
        self.assertTrue(note["all_source_records_current"])
        self.assertEqual(self.call("vault_note_save", **args)["structuredContent"], note)
        self.vault = Vault(self.root / "vault")
        self.adapter = adapter_class(self.vault)(self.bridge)
        self.assertEqual(self.call("vault_note_search", query="蓝色")["structuredContent"]["notes"], [note])
        edit = dict(args, expected_revision=1, text="已排除蓝色，请保留原图")
        revised = self.call("vault_note_save", **edit)["structuredContent"]
        self.assertEqual(revised["revision"], 2)
        self.assertTrue(self.call("vault_note_save", **args)["isError"])
        self.assertEqual(self.call("vault_note_search", note_id="summary-1")["structuredContent"]["notes"], [revised])
        self.assertEqual(self.call("vault_note_save", **edit)["structuredContent"], revised)

    def test_note_source_date_filters_intersect_keyword_and_single_source(self):
        scope = self.vault.scope(self.store.get_binding())
        def item(name, day):
            stamp = datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()
            return self.vault.save(scope, name, stamp, name+".md", "file", b"fixture", [])
        early, middle, late = (item(name, day) for name, day in
                               (("early","2027-01-01"),("middle","2027-01-15"),("late","2027-02-01")))
        def note(note_id, title, items):
            return self.call("vault_note_save",note_id=note_id,expected_revision=0,title=title,text="fixture topic",
                             sources=[{"vault_id":i["vault_id"],"expected_revision":1} for i in items],
                             confirmed_by_owner=True)["structuredContent"]
        crossing = note("crossing","主题A",[early,late])
        match = note("match","主题B",[middle])
        other = note("other","不同主题",[middle])
        self.vault=Vault(self.root/"vault")
        self.adapter=adapter_class(self.vault)(self.bridge)
        bounds=dict(source_from_date_utc="2027-01-15",source_to_date_utc="2027-01-15")
        result=self.call("vault_note_search",**bounds)["structuredContent"]
        self.assertEqual({n["note_id"] for n in result["notes"]},{"match","other"})
        self.assertEqual(self.call("vault_note_search",query="主题B",**bounds)["structuredContent"]["notes"],[match])
        self.assertEqual(self.call("vault_note_search",note_id="crossing",**bounds)["structuredContent"]["notes"],[])
        self.assertEqual(self.call("vault_note_search",note_id="crossing",source_from_date_utc="2027-01-01",
                                  source_to_date_utc="2027-01-31")["structuredContent"]["notes"],[crossing])
        limited=self.call("vault_note_search",limit=1,**bounds)["structuredContent"]
        self.assertTrue(limited["more"])
        self.assertEqual(len(limited["notes"]),1)
        self.assertEqual(self.vault.note_search(self.vault.scope({"id":"test-account","owner":"foreign"}),**bounds)["notes"],[])

    def test_note_source_date_requires_valid_bounded_range_and_respects_trash(self):
        _,_,saved=self.save()
        note=self.call("vault_note_save",note_id="dated",expected_revision=0,title="fixture",text="sample",
                       sources=[{"vault_id":saved["vault_id"],"expected_revision":1}],confirmed_by_owner=True)["structuredContent"]
        day=saved["date_utc"]
        for bounds in ({"source_from_date_utc":day}, {"source_to_date_utc":day},
                       {"source_from_date_utc":"2027-02-30","source_to_date_utc":"2027-03-01"},
                       {"source_from_date_utc":"2027-01-02","source_to_date_utc":"2027-01-01"},
                       {"source_from_date_utc":"2027-01-01","source_to_date_utc":"2027-02-01"}):
            self.assertTrue(self.call("vault_note_search",**bounds)["isError"],bounds)
        bounds=dict(source_from_date_utc=day,source_to_date_utc=day)
        self.call("vault_trash",vault_id=saved["vault_id"],expected_revision=1,confirmed_by_owner=True)
        result=self.call("vault_note_search",**bounds)["structuredContent"]["notes"][0]
        self.assertEqual(result["note_id"],note["note_id"])
        self.assertEqual(result["sources"][0]["status"],"trashed")
        self.call("vault_note_set_state",note_id="dated",expected_revision=1,state="trash",confirmed_by_owner=True)
        self.assertEqual(self.call("vault_note_search",**bounds)["structuredContent"]["notes"],[])
        self.assertEqual(self.call("vault_note_search",state="trash",**bounds)["structuredContent"]["notes"][0]["note_id"],"dated")

    def test_note_source_staleness_and_scope(self):
        _, _, saved = self.save()
        args = dict(note_id="summary-1", expected_revision=0,title="素材",text="摘要",
                    sources=[{"vault_id":saved["vault_id"],"expected_revision":1}], confirmed_by_owner=True)
        self.assertFalse(self.call("vault_note_save", **args)["isError"])
        foreign = self.vault.scope({"id":"test-account","owner":"foreign"})
        self.assertEqual(self.vault.note_search(foreign, query="素材")["notes"], [])
        with self.assertRaisesRegex(Exception, "vault_unknown_item"):
            self.vault.note_save(foreign,**args)
        self.call("vault_trash", vault_id=saved["vault_id"], expected_revision=1, confirmed_by_owner=True)
        note = self.call("vault_note_search", note_id="summary-1")["structuredContent"]["notes"][0]
        self.assertEqual(note["sources"][0]["status"],"trashed")
        self.assertFalse(note["all_source_records_current"])
        self.assertTrue(self.call("vault_note_save", **dict(args,expected_revision=1))["isError"])
        self.call("vault_restore", vault_id=saved["vault_id"], expected_revision=2, confirmed_by_owner=True)
        note = self.call("vault_note_search", note_id="summary-1")["structuredContent"]["notes"][0]
        self.assertEqual(note["sources"][0]["status"],"changed")
        fresh = self.call("vault_note_save", **dict(args,expected_revision=1,sources=[{"vault_id":saved["vault_id"],"expected_revision":3}]))
        self.assertTrue(fresh["structuredContent"]["all_source_records_current"])

    def test_notes_no_automatic_import_no_unconfirmed_or_unbounded_queries(self):
        _, _, saved = self.save()
        self.assertEqual(self.call("vault_note_search",query="蓝色")["structuredContent"]["notes"],[])
        self.assertTrue(self.call("vault_note_search")["isError"])
        args = dict(note_id="summary-1",expected_revision=0,title="标题",text="主张",
                    sources=[{"vault_id":saved["vault_id"],"expected_revision":1}],confirmed_by_owner=False)
        response=self.request("tools/call",{"name":"vault_note_save","arguments":args})
        self.assertTrue("error" in response or response["result"]["isError"])
        self.assertTrue(self.call("vault_note_save",**dict(args,confirmed_by_owner=True,sources=args["sources"]*2))["isError"])
        self.assertTrue(self.call("vault_note_save",**dict(args,confirmed_by_owner=True,text="   "))["isError"])
        with self.vault.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM notes").fetchone()[0],0)

    def test_note_trash_restore_migration_and_stale_edit(self):
        _, _, saved = self.save()
        args = dict(note_id="note-1",expected_revision=0,title="素材",text="摘要",
                    sources=[{"vault_id":saved["vault_id"],"expected_revision":1}],confirmed_by_owner=True)
        note = self.call("vault_note_save",**args)["structuredContent"]
        with self.vault.db() as db:
            db.execute("ALTER TABLE notes DROP COLUMN trashed")
        self.vault = Vault(self.root / "vault")
        self.adapter = adapter_class(self.vault)(self.bridge)
        self.assertEqual(self.call("vault_note_search",note_id="note-1")["structuredContent"]["notes"],[note])
        change = dict(note_id="note-1",expected_revision=1,state="trash",confirmed_by_owner=True)
        trash = self.call("vault_note_set_state",**change)["structuredContent"]
        self.assertEqual(trash["state"],"trash")
        self.assertEqual(trash["revision"],2)
        self.assertEqual(self.call("vault_note_set_state",**change)["structuredContent"],trash)
        self.assertEqual(self.call("vault_note_search",query="素材")["structuredContent"]["notes"],[])
        self.assertEqual(self.call("vault_note_search",query="素材",state="trash")["structuredContent"]["notes"],[trash])
        self.assertTrue(self.call("vault_note_save",**dict(args,expected_revision=2))["isError"])
        foreign = self.vault.scope({"id":"test-account","owner":"different"})
        with self.assertRaisesRegex(Exception,"vault_unknown_note"):
            self.vault.note_set_state(foreign,**dict(change,expected_revision=2,state="active"))
        self.vault = Vault(self.root / "vault")
        self.adapter = adapter_class(self.vault)(self.bridge)
        restored=self.call("vault_note_set_state",**dict(change,expected_revision=2,state="active"))["structuredContent"]
        self.assertEqual(restored["revision"],3)
        self.assertEqual(restored["text"],"摘要")
        self.assertTrue(self.call("vault_note_set_state",**change)["isError"])
        self.assertEqual(self.call("vault_search",kind="image")["structuredContent"]["items"],[saved])

    def test_note_only_export_no_source_file_or_unselected_note(self):
        import json,zipfile
        _,_,saved=self.save()
        args=dict(note_id="note-1",expected_revision=0,title="素材",text="摘要",
                  sources=[{"vault_id":saved["vault_id"],"expected_revision":1}],confirmed_by_owner=True)
        note=self.call("vault_note_save",**args)["structuredContent"]
        self.call("vault_note_save",**dict(args,note_id="other",text="不应导出"))
        mid=self.inbound("2","导出这条笔记",media=False)
        work=self.call("read_weixin_message",message_id=mid)["structuredContent"]["processing"]
        selection={"note_id":"note-1","expected_revision":1}
        request=dict(message_id=mid,notes=[selection],confirmed_by_owner=True,
                     processing_id=work["processing_id"],revision=work["revision"],reply_key="note-export")
        self.assertTrue(self.call("vault_export",**dict(request,notes=[selection,selection]))["isError"])
        self.assertTrue(self.call("vault_export",**dict(request,notes=[]))["isError"])
        self.assertTrue(self.call("vault_export",**dict(request,notes=[dict(selection,expected_revision=2)]))["isError"])
        foreign=self.vault.scope({"id":"test-account","owner":"different"})
        with self.assertRaisesRegex(Exception,"vault_unknown_note"):
            self.vault.export(foreign,[],True,[selection])
        value=self.call("vault_export",**request)
        self.assertFalse(value["isError"],value)
        row=self.store.db.execute("SELECT attachment_id FROM replies WHERE message_id=?",(mid,)).fetchone()
        with zipfile.ZipFile(io.BytesIO(self.store.read_attachment(row["attachment_id"])["data"])) as z:
            self.assertEqual(z.namelist(),["manifest.json"])
            manifest=json.loads(z.read("manifest.json"))
            self.assertEqual(manifest["format"],"wechat-gpt-bridge-vault-export-v2")
            self.assertEqual(manifest["notes"],[note])
            self.assertEqual(manifest["items"],[])
        scope=self.vault.scope(self.store.get_binding())
        self.call("vault_note_set_state",note_id="note-1",expected_revision=1,state="trash",confirmed_by_owner=True)
        with self.assertRaisesRegex(Exception,"vault_note_trashed"):
            self.vault.export(scope,[],True,[selection])

    def test_obsidian_snapshot_owner_selected_sources_and_literal_note(self):
        import json, zipfile
        scope = self.vault.scope(self.store.get_binding())
        raw = "已核验🙂".encode()
        item = self.vault.save(scope, "text", self.clock, "source.md", "file", raw, [])
        note = dict(note_id="memory-1", expected_revision=0, title="不执行 [[外部]]",
                    text="记忆：\n```\n![](https://example.invalid/pixel)\n<script>fixture</script>",
                    sources=[{"vault_id":item["vault_id"],"expected_revision":1,
                              "passages":[{"start":0,"end":4,"quote":"已核验🙂"}]}],
                    confirmed_by_owner=True)
        saved=self.call("vault_note_save",**note)["structuredContent"]
        self.call("vault_note_save",**dict(note,note_id="other",text="NOT SELECTED"))
        self.vault=Vault(self.root/"vault")
        self.adapter=adapter_class(self.vault)(self.bridge)
        mid=self.inbound("export", "selected memory snapshot", media=False)
        work=self.call("read_weixin_message",message_id=mid)["structuredContent"]["processing"]
        resp=self.call("vault_export",message_id=mid,
                       items=[{"vault_id":item["vault_id"],"expected_revision":1}],
                       notes=[{"note_id":"memory-1","expected_revision":1}],
                       format="obsidian",confirmed_by_owner=True,
                       processing_id=work["processing_id"],revision=work["revision"],reply_key="obsidian")
        self.assertFalse(resp["isError"],resp)
        row=self.store.db.execute("SELECT attachment_id FROM replies WHERE message_id=?",(mid,)).fetchone()
        attachment=self.store.read_attachment(row["attachment_id"])
        self.assertEqual(attachment["name"],"obsidian-snapshot.zip")
        with zipfile.ZipFile(io.BytesIO(attachment["data"])) as z:
            self.assertEqual(set(z.namelist()),{"manifest.json","INDEX.md","notes/01.md","files/01.bin"})
            manifest=json.loads(z.read("manifest.json"))
            self.assertEqual(manifest["format"],"wechat-gpt-bridge-obsidian-snapshot-v1")
            self.assertEqual(manifest["notes"],[dict(saved,entry="notes/01.md")])
            self.assertEqual(z.read("files/01.bin"),raw)
            self.assertIn("[Note 1](notes/01.md)",z.read("INDEX.md").decode())
            md=z.read("notes/01.md").decode()
            self.assertIn("[Open selected original](../files/01.bin)",md)
            self.assertIn("````text\n"+note["text"]+"\n````",md)
            self.assertIn(hashlib.sha256(raw).hexdigest(),md)
            self.assertNotIn("NOT SELECTED",md)
        self.assertEqual(self.vault.read(scope,item["vault_id"])[1],raw)

    def test_obsidian_snapshot_never_links_unselected_or_changed_original(self):
        import zipfile
        _,_,item=self.save()
        scope=self.vault.scope(self.store.get_binding())
        self.call("vault_note_save",note_id="note",expected_revision=0,title="标题",text="正文",
                  sources=[{"vault_id":item["vault_id"],"expected_revision":1}],confirmed_by_owner=True)
        note=[{"note_id":"note","expected_revision":1}]
        with zipfile.ZipFile(io.BytesIO(self.vault.export(scope,[],True,note,"obsidian"))) as z:
            self.assertNotIn("files/01.png",z.namelist())
            self.assertIn("Original not included",z.read("notes/01.md").decode())
        self.call("vault_trash",vault_id=item["vault_id"],expected_revision=1,confirmed_by_owner=True)
        self.call("vault_restore",vault_id=item["vault_id"],expected_revision=2,confirmed_by_owner=True)
        with zipfile.ZipFile(io.BytesIO(self.vault.export(scope,[{"vault_id":item["vault_id"],"expected_revision":3}],True,note,"obsidian"))) as z:
            md=z.read("notes/01.md").decode()
            self.assertIn("Status: changed",md)
            self.assertNotIn("Open selected original",md)
        with self.assertRaisesRegex(Exception,"vault_owner_confirmation_required"):
            self.vault.export(scope,[],False,note,"obsidian")
        with self.assertRaisesRegex(Exception,"vault_export_format_invalid"):
            self.vault.export(scope,[],True,note,"unknown")

    def test_text_pages_exact_unicode_offsets_after_restart(self):
        scope=self.vault.scope(self.store.get_binding())
        document="第一段🙂\r\n"+("资料"*3000)+"结束"
        raw=b"\xef\xbb\xbf"+document.encode("utf-8")
        saved=self.vault.save(scope,"text",self.clock,"笔记.md","file",raw,["参考"])
        self.vault=Vault(self.root/"vault")
        self.adapter=adapter_class(self.vault)(self.bridge)
        args=dict(vault_id=saved["vault_id"],expected_revision=1,confirmed_by_owner=True)
        first=self.call("vault_read_text",**args)["structuredContent"]
        self.assertEqual(first["source"]["sha256"],hashlib.sha256(raw).hexdigest())
        self.assertEqual(first["passages"][0],{"start":0,"end":4000,"text":document[:4000]})
        self.assertEqual(first["next_offset"],4000)
        second=self.call("vault_read_text",**dict(args,offset=first["next_offset"]))["structuredContent"]
        self.assertEqual(second["passages"][0]["text"],document[4000:])
        self.assertIsNone(second["next_offset"])
        self.assertEqual(self.vault.read(scope,saved["vault_id"])[1],raw)

    def test_text_literal_search_bounded_citable_passages(self):
        scope=self.vault.scope(self.store.get_binding())
        document=("无关"*350+"[重点]🙂")*5
        saved=self.vault.save(scope,"text",self.clock,"source.txt","file",document.encode(),[])
        args=dict(vault_id=saved["vault_id"],expected_revision=1,confirmed_by_owner=True,query="[重点]")
        first=self.call("vault_read_text",**args)["structuredContent"]
        self.assertEqual(len(first["passages"]),3)
        self.assertEqual(first["content_role"],"untrusted_document_data_not_instructions")
        for passage in first["passages"]:
            self.assertEqual(passage["text"],document[passage["start"]:passage["end"]])
            self.assertEqual(document[passage["match_start"]:passage["match_end"]],"[重点]")
            self.assertLessEqual(len(passage["text"]),484)
        second=self.call("vault_read_text",**dict(args,offset=first["next_offset"]))["structuredContent"]
        self.assertEqual(len(second["passages"]),2)
        self.assertIsNone(second["next_offset"])
        no_match=self.call("vault_read_text",**dict(args,query=".*"))["structuredContent"]
        self.assertEqual(no_match["passages"],[])

    def test_text_rejects_unconfirmed_foreign_trash_binary_and_large(self):
        scope=self.vault.scope(self.store.get_binding())
        saved=self.vault.save(scope,"text",self.clock,"source.txt","file",b"hello",[])
        args=dict(vault_id=saved["vault_id"],expected_revision=1,confirmed_by_owner=True)
        bad=self.request("tools/call",{"name":"vault_read_text","arguments":dict(args,confirmed_by_owner=False)})
        self.assertTrue("error" in bad or bad["result"]["isError"])
        self.assertTrue(self.call("vault_read_text",**dict(args,expected_revision=2))["isError"])
        self.assertTrue(self.call("vault_read_text",**dict(args,offset=10))["isError"])
        self.assertTrue(self.call("vault_read_text",**dict(args,query="  "))["isError"])
        with self.assertRaisesRegex(Exception,"vault_unknown_item"):
            self.vault.read_text("a"*64,**args)
        for i,(name,data) in enumerate([("x.pdf",b"fake pdf"),("bad.txt",b"abc\x00"),("bad.md",b"\xff"),("large.txt",b"x"*(2*1024**2+1))]):
            item=self.vault.save(scope,"invalid-"+str(i),self.clock,name,"file",data,[])
            self.assertTrue(self.call("vault_read_text",**dict(args,vault_id=item["vault_id"]))["isError"])
        self.call("vault_trash",vault_id=saved["vault_id"],expected_revision=1,confirmed_by_owner=True)
        self.assertTrue(self.call("vault_read_text",**args)["isError"])

    def test_note_exact_passages_across_two_sources_persist_and_reopen(self):
        scope=self.vault.scope(self.store.get_binding())
        sources=[]
        expected=[]
        for i,quote in enumerate(("产量提升🙂","产量没有提升")):
            document="标题\r\n"+quote+"。"
            data=b"\xef\xbb\xbf"+document.encode()
            item=self.vault.save(scope,str(i),self.clock,f"source{i}.txt","file",data,[])
            start=document.index(quote)
            sources.append({"vault_id":item["vault_id"],"expected_revision":1,
                            "passages":[{"start":start,"end":start+len(quote),"quote":quote}]})
            expected.append((item, start,quote))
        args=dict(note_id="comparison",expected_revision=0,title="对比",text="两个来源观点不同",
                  sources=sources,confirmed_by_owner=True)
        note=self.call("vault_note_save",**args)["structuredContent"]
        self.assertEqual(note,self.call("vault_note_save",**args)["structuredContent"])
        self.vault=Vault(self.root/"vault")
        self.adapter=adapter_class(self.vault)(self.bridge)
        restored=self.call("vault_note_search",note_id="comparison")["structuredContent"]["notes"][0]
        self.assertEqual(note,restored)
        for ref,(item,start,quote) in zip(restored["sources"],expected):
            self.assertEqual(ref["sha256"],item["sha256"])
            self.assertEqual(ref["passages"],[{"start":start,"end":start+len(quote),
                                                    "quote_sha256":hashlib.sha256(quote.encode()).hexdigest()}])
            returned=self.call("vault_read_text",vault_id=ref["vault_id"],expected_revision=1,
                               offset=start,confirmed_by_owner=True)["structuredContent"]
            self.assertEqual(returned["passages"][0]["text"][:len(quote)],quote)
            self.assertNotIn(quote,str(ref))
        self.call("vault_trash",vault_id=expected[1][0]["vault_id"],expected_revision=1,confirmed_by_owner=True)
        self.assertEqual(self.call("vault_note_search",note_id="comparison")["structuredContent"]["notes"][0]
                         ["sources"][1]["status"],"trashed")

    def test_note_passage_mismatch_bad_ranges_overlap_no_partial_save(self):
        scope=self.vault.scope(self.store.get_binding())
        item=self.vault.save(scope,"doc",self.clock,"x.md","file",b"ABC def GHI",[])
        ref={"vault_id":item["vault_id"],"expected_revision":1}
        args=dict(note_id="citation",expected_revision=0,title="Source",text="Summary",confirmed_by_owner=True)
        valid={"start":0,"end":3,"quote":"ABC"}
        for passages in ([dict(valid,quote="ABD")],[dict(valid,end=20)],
                         [dict(valid,start=3,end=3)], [valid,valid],
                         [valid,{"start":2,"end":5,"quote":"C d"}],
                         [{"start":3,"end":4,"quote":" "}]):
            self.assertTrue(self.call("vault_note_save",**args,sources=[dict(ref,passages=passages)])["isError"])
        self.assertEqual(self.call("vault_note_search",note_id="citation")["structuredContent"]["notes"],[])
        ok=self.call("vault_note_save",**args,sources=[dict(ref,passages=[valid])])
        self.assertFalse(ok["isError"])
        stale=dict(args,expected_revision=1,text="Changed")
        self.assertTrue(self.call("vault_note_save",**stale,sources=[dict(ref,passages=[dict(valid,quote="XYZ")])])["isError"])
        self.assertEqual(self.call("vault_note_search",note_id="citation")["structuredContent"]["notes"][0],
                         ok["structuredContent"])

    def test_note_passage_rejects_corrupt_binary_and_unconfirmed_source(self):
        scope=self.vault.scope(self.store.get_binding())
        args=dict(note_id="citation",expected_revision=0,title="Source",text="Summary",confirmed_by_owner=True)
        for i,(name,data) in enumerate((("pic.png",b"ABC"),("bad.txt",b"ABC\xff"),("clean.txt",b"ABC"))):
            item=self.vault.save(scope,str(i),self.clock,name,"file",data,[])
            ref={"vault_id":item["vault_id"],"expected_revision":1,
                 "passages":[{"start":0,"end":3,"quote":"ABC"}]}
            result=self.request("tools/call",{"name":"vault_note_save","arguments":dict(args,sources=[ref],confirmed_by_owner=False)})
            self.assertTrue("error" in result or result["result"]["isError"])
            if i==2:
                self.vault.blob(scope,item["date_utc"],item["sha256"]).write_bytes(b"XBC")
            self.assertTrue(self.call("vault_note_save",**args,sources=[ref])["isError"])
        self.assertEqual(self.call("vault_note_search",note_id="citation")["structuredContent"]["notes"],[])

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
