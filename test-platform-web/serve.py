#!/usr/bin/env python3
"""Serve Vue SPA. API 由浏览器直连各后端端口，这里只托管静态资源。"""

from __future__ import annotations

import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.environ.get("STATIC_ROOT", "/usr/share/nginx/html")
PORT = int(os.environ.get("PORT", "80"))


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def log_message(self, fmt, *args):
        sys_stderr = __import__("sys").stderr
        sys_stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def end_headers(self):
        # 入口 HTML 每次重新获取，带内容哈希的脚本由浏览器按版本复用。
        if self.path.split("?", 1)[0] in ("/", "/index.html"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        local = self.translate_path(self.path.split("?", 1)[0])
        if not os.path.isfile(local):
            self.path = "/index.html"
        return SimpleHTTPRequestHandler.do_GET(self)

    def do_HEAD(self):
        local = self.translate_path(self.path.split("?", 1)[0])
        if not os.path.isfile(local):
            self.path = "/index.html"
        return SimpleHTTPRequestHandler.do_HEAD(self)


def main():
    os.chdir(ROOT)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print("test-platform-web static on :%s" % PORT, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
