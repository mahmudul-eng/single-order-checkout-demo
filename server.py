import hashlib
import json
import os
import re
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("ORDER_DB", ROOT / "orders.sqlite3"))
MAX_BODY = 16_384


def connect():
    db = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=10000")
    db.execute("""CREATE TABLE IF NOT EXISTS orders (
        id TEXT PRIMARY KEY, idempotency_key TEXT NOT NULL UNIQUE,
        request_hash TEXT NOT NULL, product_id TEXT NOT NULL,
        quantity INTEGER NOT NULL, customer_name TEXT NOT NULL,
        phone TEXT NOT NULL, address TEXT NOT NULL,
        total INTEGER NOT NULL, created_at INTEGER NOT NULL
    )""")
    return db


def encode_order(row):
    return {"id": row["id"], "productId": row["product_id"], "quantity": row["quantity"],
            "customerName": row["customer_name"], "phone": row["phone"],
            "address": row["address"], "total": row["total"], "createdAt": row["created_at"]}


class Handler(BaseHTTPRequestHandler):
    server_version = "SingleOrderDemo/1.0"

    def send_json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/" or path == "/index.html":
            data = (ROOT / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
        if path == "/api/health":
            return self.send_json(200, {"ok": True})
        match = re.fullmatch(r"/api/orders/([0-9a-f-]{36})", path)
        if match:
            with connect() as db:
                row = db.execute("SELECT * FROM orders WHERE id=?", (match.group(1),)).fetchone()
            if row:
                return self.send_json(200, {"order": encode_order(row)})
            return self.send_json(404, {"error": {"code": "ORDER_NOT_FOUND", "message": "অর্ডার পাওয়া যায়নি।"}})
        return self.send_json(404, {"error": {"code": "NOT_FOUND", "message": "পেজ পাওয়া যায়নি।"}})

    def do_POST(self):
        if urlparse(self.path).path != "/api/orders":
            return self.send_json(404, {"error": {"code": "NOT_FOUND", "message": "পেজ পাওয়া যায়নি।"}})
        key = self.headers.get("Idempotency-Key", "")
        if not re.fullmatch(r"[0-9a-f-]{36}", key):
            return self.send_json(400, {"error": {"code": "INVALID_IDEMPOTENCY_KEY", "message": "সঠিক অর্ডার কী পাঠান।"}})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 1 or size > MAX_BODY:
                raise ValueError()
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError()
            product = body.get("productId")
            quantity = body.get("quantity")
            name = body.get("customerName", "").strip()
            phone = body.get("phone", "").strip()
            address = body.get("address", "").strip()
            if product != "classic-runner" or type(quantity) is not int or not 1 <= quantity <= 5:
                raise ValueError()
            if not (2 <= len(name) <= 80 and re.fullmatch(r"[+0-9 ()-]{7,20}", phone) and 8 <= len(address) <= 240):
                raise ValueError()
        except (ValueError, TypeError, json.JSONDecodeError, AttributeError):
            return self.send_json(422, {"error": {"code": "VALIDATION_ERROR", "message": "নাম, ফোন, ঠিকানা ও পরিমাণ আবার যাচাই করুন।"}})

        canonical = json.dumps({"productId": product, "quantity": quantity, "customerName": name,
                                "phone": phone, "address": address}, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(canonical.encode()).hexdigest()
        order_id = key
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                existing = db.execute("SELECT * FROM orders WHERE idempotency_key=?", (key,)).fetchone()
                if existing:
                    db.execute("COMMIT")
                    if existing["request_hash"] != digest:
                        return self.send_json(409, {"error": {"code": "IDEMPOTENCY_KEY_REUSED", "message": "এই অর্ডার কী আগে অন্য তথ্যের জন্য ব্যবহার হয়েছে।"}})
                    self.send_header("Idempotency-Replayed", "true")
                    return self.send_json(200, {"order": encode_order(existing), "replayed": True})
                now = int(time.time())
                db.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (order_id, key, digest, product, quantity, name, phone, address, quantity * 4890, now))
                row = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
                db.execute("COMMIT")
            return self.send_json(201, {"order": encode_order(row), "replayed": False})
        except sqlite3.Error:
            return self.send_json(503, {"error": {"code": "TEMPORARY_FAILURE", "message": "সাময়িক সমস্যা হয়েছে। একই অর্ডার কী দিয়ে আবার চেষ্টা করুন।"}})

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    connect().close()
    print(f"Order demo ready at http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
