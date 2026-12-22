"""Offline decision examples only. No storage, network, OCR or secret scanning.
All flags must come from trusted local checks, never from message content.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class Item:
    message_id: str = ""
    owner_verified: bool = False
    private: bool = False
    known_event: bool = False
    completed: bool = False
    inspection: str = "unchecked"
    kind: str = "unknown"
    intent: str = "capture"
    allow_store: bool = False
    allow_cloud: bool = False
    readable: bool = False
    original_available: bool = False

def route(x: Item) -> str:
    if not (x.known_event and x.message_id.strip() and x.owner_verified and x.private) or x.completed:
        return "ignore"
    if x.inspection == "sensitive":
        return "local_vault_guidance_only"
    if x.inspection != "cleared":
        return "local_review"
    if x.intent == "return_original":
        return "reply_original" if x.original_available else "original_unavailable"
    if x.intent == "search":
        return "local_search"
    if x.intent in ("ask", "draft"):
        if not x.readable:
            return "request_excerpt"
        if not x.allow_cloud:
            return "ask_cloud_permission"
        return "draft_only" if x.intent == "draft" else "answer_with_evidence"
    if x.intent != "capture":
        return "clarify"
    if x.kind == "conversation":
        return "temporary_only"
    if not x.allow_store:
        return "ask_storage_permission"
    return {"sticker":"stickers", "image":"photos", "file":"files", "note":"notes",
            "article":"reading", "channel_video":"videos"}.get(x.kind,"clarify")
