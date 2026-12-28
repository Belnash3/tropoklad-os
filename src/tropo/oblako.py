"""Модели OpenAI берут не все поля и не на всяком входе. Программы за шлюзом об этом не знают: переводим здесь."""

import json
import re
import threading
from collections import OrderedDict
from urllib.parse import urlsplit

CHAT = "/chat/completions"
RESPONSES = "/responses"
ONLY = {"o3-pro", "gpt-5-pro", "gpt-5.2-pro", "gpt-5.4-pro", "gpt-5.5-pro"}
TOOLS = {"gpt-6-astra", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.3-astra"}
SAMPLING = ("temperature", "top_p", "logprobs", "top_logprobs")
rejected = {}
lock = threading.Lock()


def profile(row, path, body):
    if path == RESPONSES and not isinstance(body.get("reasoning", {}), dict):
        raise ValueError
    effort = body.get("reasoning_effort") if path == CHAT else body.get("reasoning", {}).get("effort")
    if effort is not None and not isinstance(effort, str):
        raise ValueError
    return row.url, row.model, path, effort


def adjust(row, path, body, raw):
    try:
        error = json.loads(raw)["error"]
        field = error["param"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return False
    if field not in SAMPLING or field not in body or error.get("code") not in ("unsupported_parameter", "unsupported_value"):
        return False
    with lock:
        rejected.setdefault(profile(row, path, body), set()).add(field)
    del body[field]
    return True


class History:
    """Клиент знает только call_id. Сохраняем сопутствующие рассуждения до следующих ходов."""

    def __init__(self):
        self.items = OrderedDict()
        self.lock = threading.Lock()

    def remember(self, key, output):
        reasoning = []
        with self.lock:
            for item in output:
                if item["type"] == "reasoning":
                    reasoning.append(item)
                elif item["type"] == "function_call" and reasoning:
                    self.items[key, item["call_id"]] = reasoning
                    reasoning = []
                    if len(self.items) > 64:
                        self.items.popitem(last=False)

    def get(self, key, call):
        with self.lock:
            return self.items.get((key, call), ())


def prepare(row, body, history=None):
    if urlsplit(row.url).hostname != "api.openai.com":
        return CHAT, body
    model = re.sub(r"-[0-9]{4}-[0-9]{2}-[0-9]{2}$", "", row.model)
    data = dict(body, store=False)
    if "max_tokens" in data:
        data["max_completion_tokens"] = data.pop("max_tokens")
    tools = data.get("tools") or any(m.get("tool_calls") or m["role"] == "tool" for m in body["messages"])
    effort = data.get("reasoning_effort")
    only = model in ONLY or (model.startswith("gpt-5") and "-codex" in model)
    modern = model.startswith(("gpt-5.4", "gpt-5.5", "gpt-5.6", "gpt-6"))
    responses = only or (tools and (model in TOOLS or (modern and effort not in (None, "none"))))
    if only and (effort in ("none", "minimal") or (effort == "low" and model.endswith("-pro"))):
        data.pop("reasoning_effort")
    elif ((effort == "minimal" and (model == "gpt-5.4" or model.startswith("gpt-6")))
            or (effort == "none" and model in TOOLS - {"gpt-6.1-terra"})):
        data["reasoning_effort"] = "low"
    elif tools and modern and not responses:
        data["reasoning_effort"] = "none"
    if model == "gpt-6.3-astra" and effort == "max":
        responses = True
    if model in ("gpt-6.3-astra", "gpt-6-luna"):
        data.pop("stop", None)
    default_none = model.startswith(("gpt-5.1", "gpt-5.2", "gpt-5.4")) and not only
    sampling = data.get("reasoning_effort", "none" if default_none else None) == "none"
    if only or (not sampling and model.startswith(("gpt-5", "gpt-6", "o1", "o3", "o4"))):
        for field in SAMPLING:
            data.pop(field, None)
    path = RESPONSES if responses else CHAT
    if responses:
        convert(data, row, history)
    with lock:
        for field in rejected.get(profile(row, path, data), ()):
            data.pop(field, None)
    return path, data


def convert(data, row, history):
    data.pop("n", None)
    data.pop("stream_options", None)
    data["max_output_tokens"] = data.pop("max_completion_tokens")
    data["input"] = list(inputs(data.pop("messages"), history, (row.id, row.model)))
    if "reasoning_effort" in data:
        data["reasoning"] = {"effort": data.pop("reasoning_effort")}
    data.pop("logprobs", None)
    if "response_format" in data:
        fmt = data.pop("response_format")
        if fmt["type"] == "json_schema":
            fmt = {"type": "json_schema", **fmt["json_schema"]}
        data["text"] = {"format": fmt}
    if "tools" in data:
        data["tools"] = [{"type": "function", "strict": False, **tool["function"]} for tool in data["tools"]]
    choice = data.get("tool_choice")
    if isinstance(choice, dict):
        data["tool_choice"] = {"type": "function", "name": choice["function"]["name"]}


def part(value):
    if value["type"] == "text":
        return {"type": "input_text", "text": value["text"]}
    if value["type"] == "image_url":
        image = value["image_url"]
        if not isinstance(image, dict):
            raise ValueError
        return {"type": "input_image", "image_url": image["url"], "detail": image.get("detail", "auto")}
    raise ValueError


def inputs(messages, history, key):
    seen = set()
    for message in messages:
        role, content = message["role"], message.get("content")
        if isinstance(content, list):
            content = [part(value) for value in content]
        if role == "tool":
            yield {"type": "function_call_output", "call_id": message["tool_call_id"], "output": content}
            continue
        if content or not message.get("tool_calls"):
            yield {"role": role, "content": content}
        for call in message.get("tool_calls") or ():
            if not isinstance(call["id"], str) or call["id"] in seen:
                raise ValueError
            seen.add(call["id"])
            if history:
                yield from history.get(key, call["id"])
            function = call["function"]
            yield {"type": "function_call", "call_id": call["id"], "name": function["name"], "arguments": function["arguments"]}


def call_item(item):
    return {"id": item["call_id"], "type": "function",
            "function": {"name": item["name"], "arguments": item.get("arguments", "")}}


def usage(data):
    if not isinstance(data, dict):
        raise ValueError
    result = {}
    for old, new in (("input_tokens", "prompt_tokens"), ("output_tokens", "completion_tokens"),
                     ("input_tokens_details", "prompt_tokens_details"), ("output_tokens_details", "completion_tokens_details"),
                     ("total_tokens", "total_tokens")):
        if old in data:
            result[new] = data[old]
    if "total_tokens" not in result and "prompt_tokens" in result and "completion_tokens" in result:
        result["total_tokens"] = result["prompt_tokens"] + result["completion_tokens"]
    return result


def finish(data, calls):
    if data.get("error") or data.get("status") not in (None, "completed", "incomplete"):
        raise ValueError
    if data.get("status") == "incomplete":
        reason = data["incomplete_details"]["reason"]
        if reason == "content_filter":
            return reason
        if reason != "max_output_tokens":
            raise ValueError
        return "length"
    return "tool_calls" if calls else "stop"


def metadata(data, model):
    return {"id": data.get("id", ""), "model": data.get("model", model), "created": data.get("created_at", 0)}


def answer(data, row, history=None):
    words, calls = [], []
    message = {"role": "assistant"}
    for item in data["output"]:
        if item["type"] == "message":
            for value in item["content"]:
                if value["type"] == "output_text":
                    words.append(value["text"])
                elif value["type"] == "refusal":
                    message["refusal"] = value["refusal"]
        elif item["type"] == "function_call":
            calls.append(call_item(item))
    message["content"] = "".join(words) or None
    reason = finish(data, calls)
    if calls:
        message["tool_calls"] = calls
        if history:
            history.remember((row.id, row.model), data["output"])
    elif not words and "refusal" not in message and reason == "stop":
        raise ValueError
    choice = {"index": 0, "message": message, "finish_reason": reason}
    return {**metadata(data, row.model), "object": "chat.completion", "choices": [choice],
            "usage": usage(data.get("usage") or {})}


def chunks(events, row, history):
    meta = metadata({}, row.model)
    calls = {}
    arguments = set()
    started = False
    for event in events:
        kind = event["type"]
        delta, reason = {}, None
        if kind == "response.created":
            if not isinstance(event["response"], dict):
                raise ValueError
            meta = metadata(event["response"], row.model)
        elif kind == "response.output_text.delta":
            delta["content"] = event["delta"]
        elif kind == "response.refusal.delta":
            delta["refusal"] = event["delta"]
        elif kind in ("response.output_item.added", "response.output_item.done") and event["item"]["type"] == "function_call":
            position = event["output_index"]
            if position in calls:
                continue
            index = len(calls)
            calls[position] = index
            if event["item"].get("arguments"):
                arguments.add(index)
            delta["tool_calls"] = [{"index": index, **call_item(event["item"])}]
        elif kind in ("response.function_call_arguments.delta", "response.function_call_arguments.done"):
            index = calls[event["output_index"]]
            if kind.endswith(".done") and index in arguments:
                continue
            arguments.add(index)
            piece = event["arguments"] if kind.endswith(".done") else event["delta"]
            delta["tool_calls"] = [{"index": index, "function": {"arguments": piece}}]
        elif kind in ("response.completed", "response.incomplete"):
            result = event["response"]
            reason = finish({"status": kind.split(".")[1], **result}, calls)
            history.remember((row.id, row.model), result.get("output", []))
        elif kind in ("response.failed", "error"):
            raise ValueError
        else:
            continue
        if not started:
            delta["role"] = "assistant"
            started = True
        choice = {"index": 0, "delta": delta, "finish_reason": reason}
        yield {**meta, "object": "chat.completion.chunk", "choices": [choice]}
        if reason:
            if result.get("usage"):
                yield {**meta, "object": "chat.completion.chunk", "choices": [], "usage": usage(result["usage"])}
            return
    raise ValueError
