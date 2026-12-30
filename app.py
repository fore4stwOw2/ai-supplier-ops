"""Run the local, in-memory supplier review demo with python3 app.py."""

import argparse
import csv
import json
import secrets
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

import pricing
from assessment import CAPABILITIES, QUOTAS, REQUIRED, Supplier
from survey import parse_survey

ROOT = Path(__file__).resolve().parent
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/favicon.ico": ("favicon.svg", "image/svg+xml"),
}


def example(name: str) -> str:
    return (ROOT / "examples" / name).read_text(encoding="utf-8").strip()


class Workspace:
    def __init__(self):
        self.suppliers = {}
        for data in json.loads(example("suppliers.json")):
            supplier = Supplier(data["name"])
            supplier.ingest(data["claims"], data["quotas"])
            for key in data["passed"]:
                supplier.review(key, "通过", "样例回放符合核验要求。")
            for key, reason in data["failed"].items():
                supplier.review(key, "未通过", reason)
            self.suppliers[supplier.name] = supplier
        self.catalog = pricing.read_rows(example("catalog.csv"))
        self.samples = {"valid": example("quotes.csv"), "conflict": example("ambiguous.csv")}
        self.version = secrets.token_hex(12)
        self.pending = {}

    def snapshot(self):
        return {"version": self.version, "capabilities": [asdict(cap) for cap in CAPABILITIES],
                "quotas": QUOTAS, "required": len(REQUIRED), "samples": self.samples,
                "suppliers": [s.snapshot() for s in self.suppliers.values()], "catalog": self.catalog}

    def matching_name(self, name: str) -> str | None:
        normalized = pricing.normalize(name)
        return next((n for n in self.suppliers if pricing.normalize(n) == normalized), None)

    def change(self, body: dict):
        if body.get("version") != self.version:
            raise ValueError("数据已变动，请刷新页面并重新预览")
        action = body["action"]
        if action == "import":
            data = parse_survey(body["csv"])
            data["name"] = self.matching_name(data["name"]) or data["name"]
            return data
        if action == "preview":
            plan = pricing.preview(body["csv"], self.catalog)
            if not plan["blocked"] and plan["changes"]:
                # A preview belongs to this exact CSV and workspace revision.
                if len(self.pending) >= 16:
                    self.pending.pop(next(iter(self.pending)))
                plan["ticket"] = secrets.token_hex(12)
                self.pending[plan["ticket"]] = body["csv"]
            return plan
        if action == "apply":
            if self.pending.get(body.get("ticket")) != body["csv"]:
                raise ValueError("请先预览当前报价")
            self.catalog = pricing.apply(body["csv"], self.catalog)
        elif action == "reset":
            original = Workspace()
            self.suppliers, self.catalog = original.suppliers, original.catalog
        elif action == "review":
            supplier = self.suppliers.get(body.get("name"))
            if supplier is None:
                raise ValueError("供应商不存在，请刷新页面")
            supplier.review(body["key"], body["result"], body["evidence"])
        elif action == "survey":
            name = body["name"].strip()
            if not name or len(name) > 24:
                raise ValueError("请输入 1 至 24 字的供应商名称")
            if body.get("create"):
                if self.matching_name(name) is not None:
                    raise ValueError("同名供应商已存在，请从供应商列表编辑问卷")
                supplier = Supplier(name)
            else:
                supplier = self.suppliers.get(name)
                if supplier is None:
                    raise ValueError("供应商不存在，请刷新页面")
            supplier.ingest(body["claims"], body["quotas"])
            self.suppliers[name] = supplier
        else:
            raise ValueError("未知动作")
        self.pending.clear()
        self.version = secrets.token_hex(12)
        return self.snapshot()


class Handler(BaseHTTPRequestHandler):
    server_version = "LensOps/1.0"

    def version_string(self):
        return self.server_version

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        super().end_headers()

    def respond(self, data, status=200, mime="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") not in self.server.allowed_hosts:
            return self.send_error(403)
        if self.path == "/api":
            with self.server.lock:
                result = self.server.workspace.snapshot()
            return self.respond(result)
        if self.path not in STATIC:
            return self.send_error(404)
        filename, mime = STATIC[self.path]
        self.respond((ROOT / "web" / filename).read_bytes(), mime=mime)

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        host = self.headers.get("Host")
        if (self.path != "/api" or host not in self.server.allowed_hosts
                or self.headers.get("Origin") != f"http://{host}"
                or self.headers.get_content_type() != "application/json"):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 131072:
                raise ValueError("请求须在 128 KiB 以内")
            body = json.loads(self.rfile.read(size))
            with self.server.lock:
                result = self.server.workspace.change(body)
        except (KeyError, AttributeError, TypeError, csv.Error, json.JSONDecodeError):
            return self.respond({"error": "请检查输入格式或刷新页面"}, 400)
        except ValueError as exc:
            return self.respond({"error": str(exc)}, 400)
        self.respond(result)


def create_server(port: int = 8765) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.host = f"127.0.0.1:{server.server_port}"
    server.allowed_hosts = {server.host, f"localhost:{server.server_port}"}
    server.workspace = Workspace()
    server.lock = Lock()
    return server


def main():
    parser = argparse.ArgumentParser(description="AI 模型供应商接入工作台")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with create_server(args.port) as server:
        print(f"打开 http://{server.host}  ·  Ctrl+C 退出并清空演示数据", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
