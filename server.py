"""
CloudSail 智能客服 · 本地代理服务器
解决浏览器直接请求 Dify API 的 CORS / Cloudflare 问题
使用 requests 库进行转发，自带浏览器级别的 TLS/UA 支持

用法:
  pip install requests  (仅首次)
  python server.py
  浏览器打开 http://localhost:8080/smart-agent.html
"""

import http.server
import os
import sys
import threading

try:
    import requests
except ImportError:
    print("正在安装 requests ...")
    os.system(f"{sys.executable} -m pip install requests -q")
    import requests

PORT = 8080
DIFY_HOST = "https://api.dify.ai"
DIR = os.path.dirname(os.path.abspath(__file__))

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Accept": "application/json, text/event-stream",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
})


class ProxyHandler(http.server.SimpleHTTPRequestHandler):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIR, **kwargs)

    def do_OPTIONS(self):
        self.send_response(200)
        self._cors()
        self.end_headers()

    def do_POST(self):
        if self.path.startswith("/api/"):
            self._proxy("POST")
        else:
            self.send_error(404)

    def do_GET(self):
        if self.path.startswith("/api/"):
            self._proxy("GET")
        else:
            super().do_GET()

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")

    def _proxy(self, method="POST"):
        dify_path = self.path[4:]
        target = DIFY_HOST + dify_path

        headers = {"Content-Type": self.headers.get("Content-Type", "application/json")}
        auth = self.headers.get("Authorization", "")
        if auth:
            headers["Authorization"] = auth

        body = None
        if method == "POST":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b""

        try:
            resp = SESSION.request(method, target, data=body, headers=headers, stream=True, timeout=300)
        except Exception as exc:
            self.send_response(502)
            self._cors()
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"Proxy error: {exc}".encode())
            return

        self.send_response(resp.status_code)
        self._cors()

        ct = resp.headers.get("Content-Type", "application/json")
        self.send_header("Content-Type", ct)

        is_stream = "text/event-stream" in ct
        if is_stream:
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        if is_stream:
            try:
                for chunk in resp.iter_content(chunk_size=512):
                    if chunk:
                        self.wfile.write(chunk)
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
        else:
            self.wfile.write(resp.content)

    def log_message(self, fmt, *args):
        msg = fmt % args
        sys.stderr.write(f"  {msg}\n")


class QuietServer(http.server.HTTPServer):
    allow_reuse_address = True


def main():
    print(f"""
 ╔═══════════════════════════════════════════════╗
 ║  CloudSail 智能客服 · 本地服务器              ║
 ║  地址: http://localhost:{PORT}                  ║
 ║  页面: http://localhost:{PORT}/smart-agent.html ║
 ║  按 Ctrl+C 停止                               ║
 ╚═══════════════════════════════════════════════╝
""")

    r = SESSION.head(DIFY_HOST, timeout=10)
    if r.status_code < 500:
        print(f"  ✓ Dify API 连接正常 (status {r.status_code})")
    else:
        print(f"  ✗ Dify API 可能有问题 (status {r.status_code})")

    server = QuietServer(("0.0.0.0", PORT), ProxyHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
        server.server_close()


if __name__ == "__main__":
    main()
