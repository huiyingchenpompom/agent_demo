"""Local model transport. No API key, remote fallback, proxy or redirects."""
import json
import os

import httpx

from .trace import record

HOST = "http://127.0.0.1:11434"
ALLOWED = ("qwen3:4b", "qwen3:8b")


def choices(tools):
    """Compile only parameterless actions and the bounded citation ID into labels."""
    options = {}
    for name, spec in tools.items():
        fields = spec["function"]["parameters"]["properties"]
        if not fields:
            options[name] = (name, {})
        elif name == "cite" and set(fields) == {"id"}:
            for ref in fields["id"]["enum"]:
                options[f"cite:{ref}"] = (name, {"id": ref})
        else:
            raise ValueError("Unsupported local tool schema")
    return options


def choose(messages, tools, system, timeout):
    model = os.getenv("AFTERCARE_LOCAL_MODEL", "qwen3:4b")
    if model not in ALLOWED:
        raise ValueError("Unsupported local model tag")
    options = choices(tools)
    menu = "\n".join(f"{label} {tools[action]['function']['description']}"
                     for label, (action, _) in options.items())
    # A small local model only selects a label. No free-form SQL or arguments.
    system += '\n只输出一个 JSON 对象，字段 action 从下列选项中选一个。\n' + menu + '\n/no_think'
    body = {
        "model": model, "stream": False, "think": False,
        "messages": [{"role": "system", "content": system}, *messages],
        "format": {"type": "object", "required": ["action"], "additionalProperties": False,
                   "properties": {"action": {"type": "string", "enum": list(options)}}},
        "options": {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 40},
        "keep_alive": "5m",
    }
    with record(model, tools) as entry, httpx.Client(trust_env=False, follow_redirects=False) as client:
        response = client.post(HOST + "/api/chat", json=body, timeout=timeout)
        response.raise_for_status()
        data = response.json()
        if data.get("model") != model or not data.get("done") or data.get("done_reason") != "stop":
            raise ValueError("Incomplete or unexpected local response")
        entry.update(tokens_in=data.get("prompt_eval_count"), tokens_out=data.get("eval_count"))
        result = json.loads(data["message"]["content"])
        if not isinstance(result, dict) or set(result) != {"action"}:
            raise ValueError("Expected exactly one action")
        name, args = options[result["action"]]
        entry["action"] = name
        return name, args
