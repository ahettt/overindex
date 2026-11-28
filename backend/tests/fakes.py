"""A scripted stand-in for the Groq client: returns OpenAI-format responses."""
import json


def tool_call(name, args, i=0):
    return {"id": f"call_{name}_{i}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


def turn(*calls, content="", reasoning=""):
    msg = {"role": "assistant", "content": content}
    if reasoning:
        msg["reasoning"] = reasoning
    if calls:
        msg["tool_calls"] = list(calls)
    return {"choices": [{"message": msg}]}


class FakeLLM:
    """Replays a list of responses; the last one repeats when the script runs out."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    async def generate(self, messages, **kw):
        self.requests.append({"messages": [dict(m) for m in messages], **kw})
        if len(self.responses) > 1:
            return self.responses.pop(0)
        return self.responses[0]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return None
