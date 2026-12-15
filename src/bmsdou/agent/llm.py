# -*- coding: utf-8 -*-
"""阶段 5 · 多模型适配层（OpenAI 兼容接口，官方兼容性加分项底座）。

设计红线（证据契约 / 反幻觉）：LLM 在本项目里**只做三件事**——
  ① 选择规则组合 ② 解释机理 ③ 组织报告。
结论全部出自确定性规则引擎；本模块提供的 `explain_findings()` 把已判定的结构化
结论喂给模型，system prompt 明令禁止模型新增/修改/删除任何结论或数字，
只准基于给定证据做机理解释。模型的自由发挥在架构层无处落地。

厂商适配走统一 OpenAI 兼容 chat/completions 协议：DeepSeek、通义 Qwen、
智谱 GLM、月之暗面 Kimi、字节豆包等只需换 base_url + model + key。
真实实测需用户本机 API Key（不进仓库）；未配置时所有调用返回结构化降级，
绝不伪造通过记录。用标准库 urllib，零第三方依赖。
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Optional

# 厂商预设：base_url + 默认模型 + 环境变量名（Key 从环境变量读，不落盘）。
PROVIDERS: dict[str, dict[str, str]] = {
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "env": "DEEPSEEK_API_KEY",
    },
    "qwen": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "env": "DASHSCOPE_API_KEY",
    },
    "glm": {
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4-plus",
        "env": "ZHIPU_API_KEY",
    },
    "kimi": {
        "base_url": "https://api.moonshot.cn/v1",
        "model": "moonshot-v1-8k",
        "env": "MOONSHOT_API_KEY",
    },
    "doubao": {
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "doubao-pro-32k",
        "env": "ARK_API_KEY",
    },
}

SYSTEM_PROMPT = (
    "你是 Bmsdou 报告的机理说明助手。只允许基于用户给出的【已判定结论】与【证据】"
    "用中文解释每一条风险背后的工程机理与整改原理。"
    "严禁：新增结论、修改任何数字或位号、臆造证据、改变严重程度。"
    "若证据不足以解释，明确写“证据不足，需人工复核”。不要输出结论清单以外的判断。"
)


@dataclass
class ModelResult:
    """一次模型调用的机读结果。"""
    provider: str
    model: str
    ok: bool
    text: str = ""
    error: str = ""
    usage: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"provider": self.provider, "model": self.model, "ok": self.ok,
                "text": self.text, "error": self.error, "usage": self.usage}


class ProviderError(RuntimeError):
    """模型调用失败（配置缺失 / 网络 / 协议 / 限流），上层据此降级。"""


def _resolve(provider: str, model: str = "",
             api_key: str = "", base_url: str = "") -> dict[str, str]:
    preset = PROVIDERS.get(provider)
    if not preset:
        raise ProviderError("未知厂商：%s（可选：%s）"
                            % (provider, "/".join(PROVIDERS)))
    key = api_key or os.environ.get(preset["env"], "")
    return {
        "model": model or preset["model"],
        "api_key": key,
        "base_url": (base_url or preset["base_url"]).rstrip("/"),
        "env": preset["env"],
    }


def has_credentials(provider: str) -> bool:
    """检查某厂商是否已配置 Key（用于实测矩阵如实标注，不触发网络）。"""
    try:
        cfg = _resolve(provider)
    except ProviderError:
        return False
    return bool(cfg["api_key"])


def _build_prompt(findings: list[dict[str, Any]]) -> str:
    """把结构化结论序列化成受限输入，模型只能据此解释。"""
    blocks: list[str] = []
    for i, f in enumerate(findings, 1):
        evidences = f.get("evidences") or []
        ev_lines = []
        for e in evidences:
            ev_lines.append("- %s.%s 网络=%s 坐标=(%s,%s) 值=%s" % (
                e.get("ref", ""), e.get("pin", ""), e.get("net", "-"),
                e.get("x", "-"), e.get("y", "-"), e.get("value", "-")))
        blocks.append(
            "[结论%d] %s｜等级=%s｜规则=%s\n判定：%s\n证据：\n%s"
            % (i, f.get("title", ""), f.get("severity", ""),
               f.get("ruleId", ""), f.get("message", ""),
               "\n".join(ev_lines) or "- （无证据，需人工复核）"))
    return ("【已判定结论（不可更改）】\n" + "\n\n".join(blocks)
            + "\n\n请逐条解释机理与整改原理，不要复述清单，不要新增判断。")


def _post_json(url: str, payload: dict[str, Any], key: str,
               timeout: int) -> dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer %s" % key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise ProviderError("HTTP %s：%s" % (e.code, e.read().decode("utf-8", "replace")[:300]))
    except urllib.error.URLError as e:
        raise ProviderError("网络错误：%s" % e.reason)
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        raise ProviderError("响应非 JSON：%s" % body[:200])


def call_model(provider: str, prompt: str, model: str = "",
               api_key: str = "", base_url: str = "",
               timeout: int = 60, transport=None) -> ModelResult:
    """调用兼容 chat/completions 端点。transport 可注入用于测试（mock）。

    未配置 Key 时直接返回 ok=False 的降级结果，不发网络请求。
    """
    try:
        cfg = _resolve(provider, model=model, api_key=api_key, base_url=base_url)
    except ProviderError as e:
        return ModelResult(provider, model, False, error=str(e))
    if not cfg["api_key"]:
        return ModelResult(provider, cfg["model"], False,
                           error="未配置 %s（本机环境变量），跳过实测" % cfg["env"])
    post = transport or _post_json
    try:
        resp = post(cfg["base_url"] + "/chat/completions", {
            "model": cfg["model"],
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
        }, cfg["api_key"], timeout)
        choices = resp.get("choices") or []
        if not choices:
            raise ProviderError("响应无 choices")
        text = (choices[0].get("message") or {}).get("content", "")
        return ModelResult(provider, cfg["model"], True, text=str(text),
                           usage=resp.get("usage") or {})
    except ProviderError as e:
        return ModelResult(provider, cfg["model"], False, error=str(e))
    except Exception as e:  # 网络层意外异常也降级，不裸抛
        return ModelResult(provider, cfg["model"], False,
                           error="%s：%s" % (type(e).__name__, e))


def explain_findings(provider: str, findings: list[dict[str, Any]], **kwargs) -> ModelResult:
    """对已判定结论做机理解释（受限 prompt，模型不得改结论）。"""
    return call_model(provider, _build_prompt(findings), **kwargs)


def pick_provider(preferred: str = "") -> str:
    """选一个已配置 Key 的厂商：preferred 优先，否则按预设顺序取第一个；都没有返回 ""。"""
    order = ([preferred] if preferred else []) + [p for p in PROVIDERS if p != preferred]
    for name in order:
        if name in PROVIDERS and has_credentials(name):
            return name
    return ""


def missing_env_names() -> list[str]:
    """尚未配置 Key 的环境变量名（给报告/日志如实写明"为什么跳过"）。"""
    return [cfg["env"] for name, cfg in PROVIDERS.items() if not has_credentials(name)]


def probe_matrix(findings: list[dict[str, Any]], providers: Optional[list[str]] = None,
                 **kwargs) -> list[ModelResult]:
    """对多家厂商跑同一套样例，产出实测矩阵（未配 Key 的如实记跳过）。"""
    return [explain_findings(p, findings, **kwargs) for p in (providers or PROVIDERS)]


__all__ = [
    "PROVIDERS", "SYSTEM_PROMPT", "ModelResult", "ProviderError",
    "has_credentials", "call_model", "explain_findings", "probe_matrix",
    "pick_provider", "missing_env_names",
]
