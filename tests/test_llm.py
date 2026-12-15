# -*- coding: utf-8 -*-
"""多模型适配层单测（官方兼容性加分项底座）。

不触发真实网络、不需要 Key：用注入的 transport mock 验证调用契约——
  * 5 家厂商预设齐全，base_url/model/env 字段完整；
  * 未配 Key 时降级为 ok=False，不发请求（绝不伪造通过）；
  * prompt 只含已判定结论，system prompt 明令禁止改结论（反幻觉架构）；
  * 5 家走同一套样例能产出矩阵；协议/网络异常被吞成降级不裸抛。
"""
import unittest

from bmsdou.agent.llm import (
    PROVIDERS, SYSTEM_PROMPT, ModelResult, ProviderError, call_model,
    explain_findings, has_credentials, probe_matrix,
)

SAMPLE = [{
    "title": "高压侧与低压侧共地", "severity": "high",
    "ruleId": "isolation.shunt_common_ground", "message": "分流电阻直接落在系统地",
    "evidences": [{"ref": "Rs", "pin": "2", "net": "GND", "x": 320, "y": 300,
                   "value": ""}],
}]


def ok_transport(url, payload, key, timeout):
    return {"choices": [{"message": {"content": "共地使隔离栅失效"}}],
            "usage": {"total_tokens": 42}}


class LlmTest(unittest.TestCase):
    def test_five_providers_configured(self):
        self.assertGreaterEqual(len(PROVIDERS), 5)
        for name, cfg in PROVIDERS.items():
            self.assertIn("base_url", cfg)
            self.assertIn("model", cfg)
            self.assertIn("env", cfg)
            self.assertTrue(cfg["base_url"].startswith("https://"))

    def test_no_key_degrades_without_network(self):
        def boom(*a, **k):
            raise AssertionError("未配 Key 时不应发网络请求")
        r = call_model("deepseek", "hello", api_key="", transport=boom)
        self.assertFalse(r.ok)
        self.assertIn("DEEPSEEK_API_KEY", r.error)

    def test_unknown_provider_degrades(self):
        r = call_model("no-such-vendor", "hello", transport=ok_transport)
        self.assertFalse(r.ok)
        self.assertIn("未知厂商", r.error)

    def test_call_contract(self):
        seen = {}

        def transport(url, payload, key, timeout):
            seen["url"] = url
            seen["payload"] = payload
            seen["key"] = key
            return ok_transport(url, payload, key, timeout)

        r = call_model("deepseek", "hello", api_key="sk-test", transport=transport)
        self.assertTrue(r.ok)
        self.assertEqual(r.text, "共地使隔离栅失效")
        self.assertEqual(r.usage["total_tokens"], 42)
        self.assertTrue(seen["url"].endswith("/chat/completions"))
        self.assertEqual(seen["key"], "sk-test")
        self.assertEqual(seen["payload"]["messages"][0]["role"], "system")
        self.assertEqual(seen["payload"]["model"], PROVIDERS["deepseek"]["model"])

    def test_anti_hallucination_prompt(self):
        seen = {}

        def transport(url, payload, key, timeout):
            seen["payload"] = payload
            return ok_transport(url, payload, key, timeout)

        explain_findings("glm", SAMPLE, api_key="k", transport=transport)
        sys_msg = seen["payload"]["messages"][0]["content"]
        user_msg = seen["payload"]["messages"][1]["content"]
        self.assertEqual(sys_msg, SYSTEM_PROMPT)
        for token in ("严禁", "新增结论", "臆造证据"):
            self.assertIn(token, sys_msg)
        self.assertIn("Rs.2", user_msg)
        self.assertIn("GND", user_msg)
        self.assertIn("isolation.shunt_common_ground", user_msg)

    def test_probe_matrix_five_providers(self):
        results = probe_matrix(SAMPLE, api_key="k", transport=ok_transport)
        self.assertEqual(len(results), 5)
        self.assertTrue(all(isinstance(r, ModelResult) for r in results))
        self.assertTrue(all(r.ok for r in results))
        self.assertEqual({r.provider for r in results}, set(PROVIDERS))

    def test_http_error_degrades(self):
        def bad(url, payload, key, timeout):
            raise ProviderError("HTTP 401：invalid key")
        r = call_model("qwen", "hello", api_key="k", transport=bad)
        self.assertFalse(r.ok)
        self.assertIn("401", r.error)

    def test_unexpected_error_degrades(self):
        def bad(url, payload, key, timeout):
            raise ValueError("weird")
        r = call_model("kimi", "hello", api_key="k", transport=bad)
        self.assertFalse(r.ok)
        self.assertIn("ValueError", r.error)

    def test_has_credentials_no_key(self):
        # 环境变量默认没有这些 Key 时应为 False；若用户机器已配置则为 True，均合法。
        self.assertIsInstance(has_credentials("deepseek"), bool)


if __name__ == "__main__":
    unittest.main()
