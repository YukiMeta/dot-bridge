import unittest
from dataclasses import replace
from router import Item, route

class Routing(unittest.TestCase):
    def test_cases(self):
        base = Item(message_id="synthetic", owner_verified=True, private=True, known_event=True,
                    inspection="cleared", allow_store=True, kind="image")
        checks = [
            (dict(private=False), "ignore"), (dict(known_event=False), "ignore"),
            (dict(message_id=""), "ignore"), (dict(owner_verified=False), "ignore"),
            (dict(completed=True), "ignore"), (dict(inspection="unchecked"), "local_review"),
            (dict(inspection="sensitive",intent="ask",allow_cloud=True), "local_vault_guidance_only"),
            (dict(inspection="sensitive",intent="return_original",original_available=True), "local_vault_guidance_only"),
            (dict(kind="sticker"), "stickers"), (dict(), "photos"), (dict(kind="note"), "notes"),
            (dict(kind="conversation"), "temporary_only"), (dict(kind="article"), "reading"),
            (dict(kind="channel_video",intent="ask"), "request_excerpt"),
            (dict(intent="draft",readable=True), "ask_cloud_permission"),
            (dict(intent="draft",readable=True,allow_cloud=True), "draft_only"),
            (dict(intent="ask",readable=True,allow_cloud=True), "answer_with_evidence"),
            (dict(intent="return_original"), "original_unavailable"),
            (dict(intent="return_original",original_available=True), "reply_original"),
            (dict(allow_store=False), "ask_storage_permission"), (dict(intent="search"),"local_search"),
            (dict(intent="send_proactively"), "clarify")]
        for changes, expected in checks:
            with self.subTest(changes=changes):
                self.assertEqual(route(replace(base,**changes)),expected)
        print(len(checks), "synthetic cases")
