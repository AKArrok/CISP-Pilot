"""Loopback-only, synthetic OpenAI protocol substitute; never calls a real model.

Usage: python tests/local_demo_provider.py PORT EXCLUSIVE_EVIDENCE_JSONL
Token usage is fixed synthetic data and does not represent real tokens or cost.
"""

import argparse
import json
import re
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


PREFIX = "【离线协议替身：非真实模型回答】"
USAGE = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}


def make_reply(request):
    text = "\n".join(
        message.get("content", "")
        for message in request.get("messages", [])
        if isinstance(message.get("content"), str)
    )
    chunk = re.search(r"<chunk\s+id=([^>]*)>\s*(.*?)\s*</chunk>", text, re.DOTALL)
    if chunk:
        source = re.search(r"来源《([^》]+)》第([^\s]+)页", chunk.group(1))
        citation = f"《{source[1]}》第{source[2]}页" if source else "请求内合成资料"
        content = f"{PREFIX}\n\n{chunk.group(2)}\n\n依据：{citation} [1]"
        return "answer", {"role": "assistant", "content": content}
    content = json.dumps({"intent": "knowledge", "domain": "信息安全保障"}, ensure_ascii=False)
    functions = request.get("tools", [])
    if functions:
        name = functions[0].get("function", {}).get("name", "RouteOut")
        return "route", {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_offline_route",
                    "type": "function",
                    "function": {"name": name, "arguments": content},
                }
            ],
        }
    return "route", {"role": "assistant", "content": content}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Disable the base handler's logging, including request headers.
        pass

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        try:
            request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            kind, message = make_reply(request)
        except (ValueError, TypeError, AttributeError):
            self.send_error(400, "Invalid JSON chat request")
            return
        self.server.evidence.write(
            json.dumps(
                {
                    "model": request.get("model"),
                    "stream": bool(request.get("stream")),
                    "kind": kind,
                    "provider": "offline_protocol_substitute",
                    "usage_is_synthetic": True,
                    "usage": USAGE,
                    "real_model_cost": None,
                },
                ensure_ascii=False,
            )
            + "\n"
        )
        self.server.evidence.flush()
        common = {
            "id": "chatcmpl-offline-demo",
            "created": int(time.time()),
            "model": request.get("model", "offline-protocol-substitute"),
        }
        finish = "tool_calls" if "tool_calls" in message else "stop"
        if not request.get("stream"):
            self.send_json(
                {
                    **common,
                    "object": "chat.completion",
                    "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                    "usage": USAGE,
                }
            )
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        delta = dict(message)
        if "tool_calls" in delta:
            delta["tool_calls"] = [{"index": 0, **delta["tool_calls"][0]}]
        self.send_event(
            {
                **common,
                "object": "chat.completion.chunk",
                "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
            }
        )
        self.send_event(
            {
                **common,
                "object": "chat.completion.chunk",
                "choices": [{"index": 0, "delta": {}, "finish_reason": finish}],
            }
        )
        if request.get("stream_options", {}).get("include_usage"):
            self.send_event(
                {
                    **common,
                    "object": "chat.completion.chunk",
                    "choices": [],
                    "usage": USAGE,
                }
            )
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    def do_GET(self):
        self.send_error(404)

    def send_json(self, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_event(self, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.wfile.write(b"data: " + body + b"\n\n")
        self.wfile.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("evidence_jsonl")
    args = parser.parse_args()
    with open(args.evidence_jsonl, "x", encoding="utf-8") as evidence:
        with HTTPServer(("127.0.0.1", args.port), Handler) as server:
            server.evidence = evidence
            print(
                f"ready http://127.0.0.1:{server.server_port}/v1 offline_protocol_substitute",
                flush=True,
            )
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
