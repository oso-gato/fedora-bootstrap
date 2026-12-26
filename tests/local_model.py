"""Minimal local Responses API for isolated tests of the real Codex CLI."""
from http.server import BaseHTTPRequestHandler
import json
import uuid


class LocalModel(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.context = req["input"]
        packet = req["input"][-1]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def send(event, **kw):
            message = json.dumps(dict(type=event, **kw))
            self.wfile.write(f"event: {event}\ndata: {message}\n\n".encode())
            self.wfile.flush()

        uid = "r" + uuid.uuid4().hex
        send("response.created", response={"id": uid})
        command = self.reply(packet)
        if command:
            item = dict(type="function_call", id="fc_" + uid, call_id="call_" + uid,
                        name="exec_command", arguments="")
            send("response.output_item.added", item=item, output_index=0)
            if isinstance(command, str):
                command = dict(cmd=command, yield_time_ms=20000, login=False)
            item["arguments"] = json.dumps(command)
            send("response.function_call_arguments.delta", item_id=item["id"],
                 output_index=0, delta=item["arguments"])
            send("response.output_item.done", item=item, output_index=0)
        else:
            send("response.output_item.done", item=dict(type="message", role="assistant", id=uid,
                                                       content=[dict(type="output_text", text="BoxAnswer42")]))
        send("response.completed", response={"id": uid, "usage": dict(input_tokens=1, output_tokens=1,
                                                                        total_tokens=2)})
