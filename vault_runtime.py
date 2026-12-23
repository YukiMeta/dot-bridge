"""Opt-in owner-scoped file archive on the same private MCP as WeChat.

No network, arbitrary paths, history import, model API, or automatic saving.
Run against the pinned upstream environment on a separate test host first.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import tempfile
import threading
import unicodedata

MAX_BYTES = 20 * 1024**2
DEFAULT_QUOTA = 1024**3
ID = {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,128}$"}
DAY = {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"}
KINDS = {"type": "string", "enum": ["image", "video", "voice", "file"]}


def _tool(name, description, properties, required, readonly):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": properties,
                            "required": required, "additionalProperties": False},
            "annotations": {"readOnlyHint": readonly, "destructiveHint": False,
                            "idempotentHint": True, "openWorldHint": name == "vault_return"}}


TOOLS = [
    _tool("vault_save", "Archive one explicitly requested attachment from this owner's inbound message. Never archive by default. Tags are user-approved descriptors; do not store secrets.",
          {"message_id": ID, "attachment_id": ID, "tags": {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 80}}},
          ["message_id", "attachment_id"], False),
    _tool("vault_search", "Search only explicitly archived owner files. Dates are UTC, inclusive. Use short keywords or tags; when ambiguous show candidates, do not guess.",
          {"query": {"type": "string", "maxLength": 240}, "from_date": DAY, "to_date": DAY,
           "kind": KINDS, "limit": {"type": "integer", "minimum": 1, "maximum": 20}}, [], True),
    _tool("vault_return", "Return one previously selected archive item as a file to the current owner's inbound message. Exact archived bytes; no automatic resend. Requires the current processing lease.",
          {"message_id": ID, "vault_id": ID, "processing_id": ID, "revision": {"type": "integer", "minimum": 1}, "reply_key": ID},
          ["message_id", "vault_id", "processing_id", "revision", "reply_key"], False),
    _tool("vault_status", "Read counts and bytes of this owner's archive, not paths or content.", {}, [], True),
]


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _error(code):
    from wechat_dot_bridge.errors import BridgeError
    return BridgeError(code)


def _private_file(path: Path, *, create=False):
    flags = os.O_NOFOLLOW | (os.O_RDWR | os.O_CREAT if create else os.O_RDONLY)
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1:
            raise _error("vault_unsafe_file")
        return fd
    except BaseException:
        os.close(fd)
        raise


class Vault:
    def __init__(self, root: Path, quota=DEFAULT_QUOTA):
        from wechat_dot_bridge.private_paths import _private_directory
        self.root = _private_directory(root)
        self.quota = quota
        self.lock = threading.RLock()
        # Per-owner scope ensures rebinding does not expose a prior vault.
        self.dbpath = self.root / "vault.sqlite3"
        os.close(_private_file(self.dbpath, create=True))
        with self.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS items (
                owner_scope TEXT NOT NULL, id TEXT NOT NULL, source_id TEXT NOT NULL,
                day TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,
                digest TEXT NOT NULL, size INTEGER NOT NULL, tags TEXT NOT NULL,
                search_text TEXT NOT NULL, PRIMARY KEY(owner_scope,id))""")
            db.execute("CREATE INDEX IF NOT EXISTS item_dates ON items(owner_scope,day,kind)")

    @contextmanager
    def db(self):
        # No symlinks, hardlinks or public DB permissions. The root is private.
        with self.lock:
            os.close(_private_file(self.dbpath))
            for suffix in ("-wal", "-shm", "-journal"):
                p = Path(str(self.dbpath) + suffix)
                if p.exists() or p.is_symlink():
                    os.close(_private_file(p))
            db = sqlite3.connect(self.dbpath)
            db.row_factory = sqlite3.Row
            try:
                with db:
                    yield db
            finally:
                db.close()

    @staticmethod
    def scope(binding):
        return _hash(json.dumps([binding["id"], binding["owner"]]).encode())

    def blob(self, owner, day, digest):
        from wechat_dot_bridge.private_paths import _private_directory
        if not re.fullmatch(r"[0-9a-f]{64}", owner) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise _error("vault_invalid_record")
        d = date.fromisoformat(day)
        folder = _private_directory(self.root / owner / f"{d.year:04d}" / f"{d.month:02d}" / f"{d.day:02d}")
        return folder / digest

    @staticmethod
    def _read_blob(path, digest, size):
        try:
            with os.fdopen(_private_file(path), "rb") as f:
                content = f.read(MAX_BYTES + 1)
        except OSError:
            raise _error("vault_file_unavailable") from None
        if len(content) != size or _hash(content) != digest:
            raise _error("vault_integrity_failed")
        return content

    def save(self, scope, source_id, created_at, name, kind, data, tags):
        if not data or len(data) > MAX_BYTES:
            raise _error("vault_file_size")
        day = datetime.fromtimestamp(created_at, timezone.utc).date().isoformat()
        digest = _hash(data)
        item_id = "vault_" + _hash(json.dumps([scope, source_id, digest]).encode())
        with self.db() as db:
            row = db.execute("SELECT * FROM items WHERE owner_scope=? AND id=?", (scope, item_id)).fetchone()
            if row:
                self._read_blob(self.blob(scope, row["day"], row["digest"]), row["digest"], row["size"])
                return self.metadata(row)
            used = db.execute("SELECT COALESCE(SUM(size),0) FROM items").fetchone()[0]
            if used + len(data) > self.quota:
                raise _error("vault_quota_full")
            path = self.blob(scope, day, digest)
            if path.exists() or path.is_symlink():
                self._read_blob(path, digest, len(data))
            else:
                fd, tmp = tempfile.mkstemp(prefix=".archive-", dir=path.parent)
                try:
                    with os.fdopen(fd, "wb") as f:
                        f.write(data)
                        f.flush()
                        os.fsync(f.fileno())
                    os.replace(tmp, path)
                    parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                    try: os.fsync(parent)
                    finally: os.close(parent)
                finally:
                    if os.path.exists(tmp): os.unlink(tmp)
            db.execute("INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (scope, item_id, source_id, day, name, kind, digest, len(data),
                        json.dumps(tags, ensure_ascii=False), _norm(" ".join([name, *tags]))))
            return self.metadata(db.execute("SELECT * FROM items WHERE owner_scope=? AND id=?", (scope, item_id)).fetchone())

    @staticmethod
    def metadata(row):
        return {"vault_id": row["id"], "date_utc": row["day"], "name": row["name"],
                "kind": row["kind"], "sha256": row["digest"], "bytes": row["size"], "tags": json.loads(row["tags"])}

    def search(self, scope, query="", from_date=None, to_date=None, kind=None, limit=10):
        try:
            if from_date: date.fromisoformat(from_date)
            if to_date: date.fromisoformat(to_date)
            if from_date and to_date and from_date > to_date: raise ValueError()
        except ValueError:
            raise _error("vault_invalid_dates") from None
        terms = _norm(query).split()
        if not (terms or from_date or to_date or kind):
            raise _error("vault_query_required")
        filters, args = ["owner_scope=?"], [scope]
        for label, operator, value in (("day", ">=", from_date), ("day", "<=", to_date), ("kind", "=", kind)):
            if value:
                filters.append(f"{label}{operator}?"); args.append(value)
        for word in terms:
            filters.append("instr(search_text,?)>0"); args.append(word)
        with self.db() as db:
            rows = db.execute("SELECT * FROM items WHERE " + " AND ".join(filters) + " ORDER BY day DESC,id LIMIT ?", (*args, limit+1)).fetchall()
        return {"items": [self.metadata(row) for row in rows[:limit]], "more": len(rows)>limit}

    def read(self, scope, item_id):
        with self.db() as db:
            row = db.execute("SELECT * FROM items WHERE owner_scope=? AND id=?", (scope, item_id)).fetchone()
            if not row:
                raise _error("vault_unknown_item")
            return self.metadata(row), self._read_blob(self.blob(scope, row["day"], row["digest"]), row["digest"], row["size"])

    def status(self, scope):
        with self.db() as db:
            count, total = db.execute("SELECT count(*),coalesce(sum(size),0) FROM items WHERE owner_scope=?", (scope,)).fetchone()
        return {"files": count, "bytes": total, "quota_bytes": self.quota}


def adapter_class(vault):
    """Extend the pinned SDK's discovery and call dispatch; unchanged Events."""
    import anyio
    import mcp_types as types
    from jsonschema import Draft202012Validator
    from wechat_dot_bridge.sdk_adapter import SDKAdapter
    from wechat_dot_bridge.errors import BridgeError
    schemas = {t["name"]: t["inputSchema"] for t in TOOLS}

    class VaultAdapter(SDKAdapter):
        async def _list_tools(self, ctx, params):
            result = await super()._list_tools(ctx, params)
            return result.model_copy(update={"tools": [*result.tools, *(types.Tool.model_validate(t) for t in TOOLS)]})

        async def _call_tool(self, ctx, params):
            if params.name not in schemas:
                return await super()._call_tool(ctx, params)
            raw = dict(ctx.params or {})
            args = raw.get("arguments", {})
            if set(raw) - {"name", "arguments", "_meta"} or not Draft202012Validator(schemas[params.name]).is_valid(args):
                raise BridgeError("invalid_params")
            value = await anyio.to_thread.run_sync(self._vault_call, params.name, args)
            return types.CallToolResult.model_validate(value)

        def _vault_call(self, name, args):
            store = self.bridge.store
            try:
                with store.lock:
                    binding = store._binding()
                    scope = vault.scope(binding)
                    if name == "vault_save":
                        mid, aid = args["message_id"], args["attachment_id"]
                        msg = store._message(mid, binding)
                        att = store._attachment(aid)
                        if att["message_id"] != mid:
                            raise BridgeError("vault_not_current_attachment")
                        value = store.read_attachment(aid)
                        result = vault.save(scope, aid, msg["created_at"], value["name"], value["kind"], value["data"], args.get("tags", []))
                    elif name == "vault_search":
                        result = vault.search(scope, **args)
                    elif name == "vault_status":
                        result = vault.status(scope)
                    else:
                        # A current owner message, active lease and explicit reply key are required.
                        mid = args["message_id"]
                        store._message(mid, binding)
                        meta, data = vault.read(scope, args["vault_id"])
                        staged = store.stage_import(data, "file", meta["name"])
                        # Reuse the existing owner + lease checks, durable queue, and wake path.
                        return self.bridge._call({"name": "reply_weixin_attachment", "arguments": {
                            "message_id": mid, "attachment_id": staged["attachment_id"],
                            "processing_id": args["processing_id"], "revision": args["revision"],
                            "reply_key": args["reply_key"], "final": True}})
                error = False
            except BridgeError as exc:
                result, error = {"error": self.bridge._safe_reason(exc.code)}, True
            except (OSError, sqlite3.Error, ValueError, UnicodeError):
                result, error = {"error": "vault_operation_failed"}, True
            return {"structuredContent": result, "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}], "isError": error}

    return VaultAdapter


def main(argv=None):
    from prepare_runtime import UPSTREAM, REVISION, git_output
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, required=True)
    parser.add_argument("--vault-dir", type=Path, required=True, help="separate owner-selected private directory")
    parser.add_argument("--enable-vault", action="store_true", required=True, help="explicit opt-in to per-file archive tools")
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args(argv)
    os.umask(0o077)
    source = args.upstream_dir.absolute()
    if (source.is_symlink() or git_output(source, "remote", "get-url", "origin") != UPSTREAM
            or git_output(source, "rev-parse", "HEAD") != REVISION
            or git_output(source, "status", "--porcelain", "--untracked-files=all")):
        parser.error("requires a clean, pinned upstream checkout")
    sys.path.insert(0, str(source))
    from wechat_dot_bridge import sdk_adapter, cli
    # Set only within this opt-in process; do not modify upstream source or the live service.
    config = json.loads(args.config.read_text())
    state = Path(config["state_dir"]).expanduser().absolute()
    root = args.vault_dir.expanduser().absolute()
    project = Path(__file__).absolute().parent
    for protected in (state, project, source, args.config.absolute().parent):
        if root == protected or root in protected.parents or protected in root.parents:
            parser.error("vault must be separate from bridge state, configuration and source code")
    sdk_adapter.SDKAdapter = adapter_class(Vault(root))
    return cli.main(["--config", str(args.config), "serve"])


if __name__ == "__main__":
    raise SystemExit(main())
