import copy
import json
import os
import random
import socket
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse


class _QueryResult:
    def __init__(self, data: Any, count: Optional[int] = None):
        self.data = data
        self.count = count


def _is_connection_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    markers = (
        "name or service not known",
        "getaddrinfo failed",
        "nodename nor servname provided",
        "temporary failure in name resolution",
        "connecterror",
        "connection refused",
        "timed out",
        "network is unreachable",
    )
    return isinstance(exc, (socket.gaierror, TimeoutError, OSError)) or any(m in msg for m in markers)


class FallbackStore:
    """Thread-safe in-memory + temp-disk JSON store for Supabase fallback."""

    def __init__(self, seed_tables: Dict[str, List[Dict[str, Any]]], persist_path: Optional[str] = None):
        self._lock = threading.RLock()
        self._persist_path = Path(
            persist_path or os.path.join(tempfile.gettempdir(), "iron1_runtime_db.json")
        )
        self._seed_tables = copy.deepcopy(seed_tables)
        self._tables: Dict[str, List[Dict[str, Any]]] = {}
        self._load_or_seed()

    def _load_or_seed(self) -> None:
        with self._lock:
            if self._persist_path.exists():
                try:
                    raw = json.loads(self._persist_path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict) and "orders" in raw and "services" in raw:
                        self._tables = raw
                        for key, default_rows in self._seed_tables.items():
                            self._tables.setdefault(key, copy.deepcopy(default_rows))
                        return
                except Exception:
                    pass
            self._tables = copy.deepcopy(self._seed_tables)
            self._save()

    def _save(self) -> None:
        try:
            tmp_path = self._persist_path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(self._tables, default=str), encoding="utf-8")
            tmp_path.replace(self._persist_path)
        except Exception:
            pass

    def table(self, table_name: str) -> "_LocalTableQuery":
        return _LocalTableQuery(self, table_name)


class _LocalTableQuery:
    def __init__(self, store: FallbackStore, table_name: str):
        self._store = store
        self._table_name = table_name
        self._op = "select"
        self._select_cols = "*"
        self._count_mode: Optional[str] = None
        self._payload: Any = None
        self._filters: List[Any] = []
        self._or_expr: Optional[str] = None
        self._order_col: Optional[str] = None
        self._order_desc: bool = False
        self._limit: Optional[int] = None
        self._single: bool = False

    def select(self, columns: str = "*", count: Optional[str] = None):
        if self._op == "select":
            self._op = "select"
        self._select_cols = columns or "*"
        self._count_mode = count
        return self

    def insert(self, payload: Any):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload: Dict[str, Any]):
        self._op = "update"
        self._payload = payload
        return self

    def upsert(self, payload: Any):
        self._op = "upsert"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col: str, val: Any):
        self._filters.append(("eq", col, val))
        return self

    def neq(self, col: str, val: Any):
        self._filters.append(("neq", col, val))
        return self

    def is_(self, col: str, val: Any):
        self._filters.append(("is", col, val))
        return self

    @property
    def not_(self):
        return _LocalNotProxy(self)

    def in_(self, col: str, vals: List[Any]):
        self._filters.append(("in", col, list(vals)))
        return self

    def or_(self, expr: str):
        self._or_expr = expr
        return self

    def order(self, col: str, desc: bool = False):
        self._order_col = col
        self._order_desc = bool(desc)
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def single(self):
        self._single = True
        return self

    def _matches(self, row: Dict[str, Any]) -> bool:
        for item in self._filters:
            op, col, val = item
            negate = op.startswith("not_")
            base_op = op[4:] if negate else op
            res = True
            if base_op == "eq":
                res = (str(row.get(col)) == str(val)) if (val is not None and row.get(col) is not None) else (row.get(col) == val)
            elif base_op == "neq":
                res = not ((str(row.get(col)) == str(val)) if (val is not None and row.get(col) is not None) else (row.get(col) == val))
            elif base_op == "is":
                if str(val).lower() == "null":
                    res = row.get(col) is None
                else:
                    res = row.get(col) == val
            elif base_op == "in":
                res = row.get(col) in val
            if negate:
                res = not res
            if not res:
                return False

        if self._or_expr:
            clauses = [c.strip() for c in self._or_expr.split(",") if c.strip()]
            matched_any = False
            for clause in clauses:
                if ".eq." in clause:
                    c_name, c_val = clause.split(".eq.", 1)
                    if str(row.get(c_name, "")) == c_val:
                        matched_any = True
                        break
            if not matched_any:
                return False
        return True

    def _enrich_row(self, row: Dict[str, Any], tables: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        out = copy.deepcopy(row)
        if self._table_name == "orders":
            if "items:" in self._select_cols or self._select_cols == "*":
                oid = out.get("id")
                order_items = [copy.deepcopy(it) for it in tables.get("order_items", []) if it.get("order_id") == oid]
                if order_items:
                    out["items"] = order_items
                else:
                    out.setdefault("items", [])
            if "timeline:" in self._select_cols:
                oid = out.get("id")
                tl = [copy.deepcopy(t) for t in tables.get("order_timeline", []) if t.get("order_id") == oid]
                tl.sort(key=lambda r: str(r.get("created_at") or ""))
                out["timeline"] = tl
        return out

    def execute(self) -> _QueryResult:
        with self._store._lock:
            tables = self._store._tables
            rows = tables.setdefault(self._table_name, [])
            now_iso = datetime.now(timezone.utc).isoformat()

            if self._op == "insert":
                items = self._payload if isinstance(self._payload, list) else [self._payload]
                inserted = []
                for item in items:
                    rec = copy.deepcopy(dict(item))
                    rec.setdefault("id", str(uuid.uuid4()))
                    rec.setdefault("created_at", now_iso)
                    if self._table_name == "orders":
                        rec.setdefault("order_number", f"IRN-{random.randint(10000, 99999)}")
                        rec.setdefault("delivery_otp", f"{random.randint(1000, 9999)}")
                        rec.setdefault("status", "PLACED")
                    rows.append(rec)
                    inserted.append(self._enrich_row(rec, tables))
                self._store._save()
                if self._single:
                    return _QueryResult(inserted[0] if inserted else None)
                return _QueryResult(inserted)

            if self._op == "upsert":
                items = self._payload if isinstance(self._payload, list) else [self._payload]
                out = []
                for item in items:
                    rec = copy.deepcopy(dict(item))
                    rid = rec.get("id")
                    existing = next((r for r in rows if rid and r.get("id") == rid), None)
                    if existing is not None:
                        existing.update(rec)
                        out.append(self._enrich_row(existing, tables))
                    else:
                        rec.setdefault("id", str(uuid.uuid4()))
                        rec.setdefault("created_at", now_iso)
                        rows.append(rec)
                        out.append(self._enrich_row(rec, tables))
                self._store._save()
                if self._single:
                    return _QueryResult(out[0] if out else None)
                return _QueryResult(out)

            if self._op == "update":
                updated = []
                for row in rows:
                    if self._matches(row):
                        row.update(copy.deepcopy(self._payload))
                        if "updated_at" in row or self._table_name in ("orders", "profiles"):
                            row["updated_at"] = now_iso
                        updated.append(self._enrich_row(row, tables))
                self._store._save()
                if self._single:
                    return _QueryResult(updated[0] if updated else None)
                return _QueryResult(updated)

            if self._op == "delete":
                kept = []
                deleted = []
                for row in rows:
                    if self._matches(row):
                        deleted.append(copy.deepcopy(row))
                    else:
                        kept.append(row)
                tables[self._table_name] = kept
                self._store._save()
                return _QueryResult(deleted)

            # select
            matched = [self._enrich_row(r, tables) for r in rows if self._matches(r)]
            if self._order_col:
                matched.sort(
                    key=lambda r: (r.get(self._order_col) is None, str(r.get(self._order_col) or "")),
                    reverse=self._order_desc,
                )
            total_count = len(matched) if self._count_mode == "exact" else None
            if self._limit is not None:
                matched = matched[: self._limit]
            if self._single:
                return _QueryResult(matched[0] if matched else None, count=total_count)
            return _QueryResult(matched, count=total_count)


class _ResilientTableQuery:
    def __init__(self, proxy: "ResilientSupabaseProxy", real_client: Any, table_name: str):
        self._proxy = proxy
        self._real_client = real_client
        self._table_name = table_name
        self._ops: List[Any] = []

    def _record(self, method: str, *args, **kwargs):
        self._ops.append((method, args, kwargs))
        return self

    def select(self, *args, **kwargs):
        return self._record("select", *args, **kwargs)

    def insert(self, *args, **kwargs):
        return self._record("insert", *args, **kwargs)

    def update(self, *args, **kwargs):
        return self._record("update", *args, **kwargs)

    def upsert(self, *args, **kwargs):
        return self._record("upsert", *args, **kwargs)

    def delete(self, *args, **kwargs):
        return self._record("delete", *args, **kwargs)

    def eq(self, *args, **kwargs):
        return self._record("eq", *args, **kwargs)

    def neq(self, *args, **kwargs):
        return self._record("neq", *args, **kwargs)

    def is_(self, *args, **kwargs):
        return self._record("is_", *args, **kwargs)

    @property
    def not_(self):
        return _ResilientNotProxy(self)

    def in_(self, *args, **kwargs):
        return self._record("in_", *args, **kwargs)

    def or_(self, *args, **kwargs):
        return self._record("or_", *args, **kwargs)

    def order(self, *args, **kwargs):
        return self._record("order", *args, **kwargs)

    def limit(self, *args, **kwargs):
        return self._record("limit", *args, **kwargs)

    def single(self, *args, **kwargs):
        return self._record("single", *args, **kwargs)

    def _replay(self, client_obj: Any):
        q = client_obj.table(self._table_name)
        for method, args, kwargs in self._ops:
            if method.startswith("not_."):
                sub = method.split(".", 1)[1]
                q = getattr(q.not_, sub)(*args, **kwargs)
            else:
                q = getattr(q, method)(*args, **kwargs)
        return q.execute()

    def execute(self):
        if self._proxy.is_live_available():
            try:
                return self._replay(self._real_client)
            except Exception as exc:
                if _is_connection_error(exc):
                    self._proxy.mark_unreachable(str(exc))
                else:
                    raise
        return self._replay(self._proxy.fallback_store)


class _LocalNotProxy:
    def __init__(self, query: _LocalTableQuery):
        self._query = query

    def eq(self, col: str, val: Any):
        self._query._filters.append(("not_eq", col, val))
        return self._query

    def is_(self, col: str, val: Any):
        self._query._filters.append(("not_is", col, val))
        return self._query

    def in_(self, col: str, vals: List[Any]):
        self._query._filters.append(("not_in", col, list(vals)))
        return self._query


class _ResilientNotProxy:
    def __init__(self, query: _ResilientTableQuery):
        self._query = query

    def eq(self, *args, **kwargs):
        return self._query._record("not_.eq", *args, **kwargs)

    def is_(self, *args, **kwargs):
        return self._query._record("not_.is_", *args, **kwargs)

    def in_(self, *args, **kwargs):
        return self._query._record("not_.in_", *args, **kwargs)


class ResilientSupabaseProxy:
    """
    Wraps the real Supabase client with a fast DNS/connection circuit-breaker.
    When Supabase is reachable, runs 100% live PostgreSQL queries.
    When Supabase is unreachable (e.g. DNS NXDOMAIN), fails open to FallbackStore in <20ms.
    """

    def __init__(self, real_client: Any, supabase_url: str, fallback_store: FallbackStore):
        self.real_client = real_client
        self.supabase_url = supabase_url
        self.fallback_store = fallback_store
        self._host = urlparse(supabase_url).hostname if supabase_url else None
        self._circuit_open_until = 0.0
        self._dns_checked_until = 0.0
        self._dns_ok = False
        self._last_error: Optional[str] = None
        self._lock = threading.Lock()

    def mark_unreachable(self, err: str) -> None:
        with self._lock:
            self._circuit_open_until = time.time() + 60.0
            self._dns_ok = False
            self._dns_checked_until = self._circuit_open_until
            self._last_error = err

    def is_live_available(self) -> bool:
        if self.real_client is None or not self._host or "your-project-id" in self._host:
            return False
        now = time.time()
        with self._lock:
            if now < self._circuit_open_until:
                return False
            if now < self._dns_checked_until:
                return self._dns_ok

        try:
            socket.getaddrinfo(self._host, 443)
            with self._lock:
                self._dns_ok = True
                self._dns_checked_until = time.time() + 30.0
                self._last_error = None
            return True
        except Exception as exc:
            self.mark_unreachable(str(exc))
            return False

    def status(self) -> Dict[str, Any]:
        live = self.is_live_available()
        return {
            "mode": "supabase" if live else "local_fallback",
            "supabase_reachable": live,
            "host": self._host,
            "last_error": self._last_error,
        }

    def table(self, name: str):
        return _ResilientTableQuery(self, self.real_client, name)
