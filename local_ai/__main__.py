"""Probe a loopback model using a single synthetic function call."""
import argparse
import os

import httpx

from aftercare.planner import PlanError, READ, select


def probe():
    model = os.getenv("AFTERCARE_LOCAL_MODEL", "qwen3:4b")
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=4) as client:
        response = client.get("http://127.0.0.1:11434/api/tags")
        response.raise_for_status()
        names = {m["name"] for m in response.json()["models"]}
    if model not in names:
        raise ValueError(f"请先安装本地模型 {model}")
    names = {k: READ[k] for k in ("search_manual", "lookup_warranty")}
    name, _ = select([{"role": "user", "content": "只查设备保修日期。"}],
                     names, None, "ollama")
    if name != "lookup_warranty":
        raise ValueError(f"工具选择错误，实际为 {name}")
    return f"{model} · 工具选择检查通过 · {name}"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.parse_args()
    try:
        print(probe())
    except (httpx.HTTPError, KeyError, ValueError, TypeError, PlanError) as exc:
        cli.error(f"请核对本机 Ollama 服务、模型标签和工具调用支持。{exc}")
