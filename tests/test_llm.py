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


class ReviewLlmTest(unittest.TestCase):
    """review 的模型解释默认路径：有 Key 就调、调崩降级并显式写进报告。"""

    @classmethod
    def setUpClass(cls):
        import os
        from bmsdou.agent.review import build_review
        from bmsdou.parser.manifest import parse_manifest
        cfg_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "src", "bmsdou", "rules", "config.yaml")
        from bmsdou.rules.config import RuleConfig
        board = parse_manifest(os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "boards", "bms-risk-board", "ground-truth-manifest.json"))
        cls.result = build_review(board, config=RuleConfig.load(cfg_path), command="test")

    def _args(self, **kw):
        import argparse
        base = dict(no_llm=False, llm_provider="", llm_model="")
        base.update(kw)
        return argparse.Namespace(**base)

    def test_no_key_marks_skipped_with_reason(self):
        import os
        from unittest import mock
        from bmsdou.cli.main import _llm_explain
        envs = [PROVIDERS[p]["env"] for p in PROVIDERS]
        with mock.patch.dict(os.environ, {k: "" for k in envs}, clear=False):
            out = _llm_explain(self.result, self._args())
        self.assertEqual(out["status"], "skipped")
        self.assertIn("未检测到", out["reason"])
        self.assertEqual(out["findings"], len(self.result.located))
        self.assertNotIn("text", out)

    def test_no_llm_flag_disables(self):
        from bmsdou.cli.main import _llm_explain
        out = _llm_explain(self.result, self._args(no_llm=True))
        self.assertEqual(out["status"], "disabled")

    def test_ok_path_includes_text_and_counts(self):
        from unittest import mock
        from bmsdou.cli.main import _llm_explain
        from bmsdou.agent.llm import ModelResult
        fake = ModelResult("deepseek", "deepseek-chat", True, text="机理解释正文",
                           usage={"total_tokens": 7})
        with mock.patch("bmsdou.agent.llm.pick_provider", return_value="deepseek"), \
             mock.patch("bmsdou.agent.llm.explain_findings", return_value=fake):
            out = _llm_explain(self.result, self._args())
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["text"], "机理解释正文")
        self.assertEqual(out["chars"], 6)

    def test_failure_degrades_and_reports_reason(self):
        from unittest import mock
        from bmsdou.cli.main import _llm_explain
        from bmsdou.agent.llm import ModelResult
        fake = ModelResult("qwen", "qwen-plus", False, error="HTTP 401：invalid key")
        with mock.patch("bmsdou.agent.llm.pick_provider", return_value="qwen"), \
             mock.patch("bmsdou.agent.llm.explain_findings", return_value=fake):
            out = _llm_explain(self.result, self._args())
        self.assertEqual(out["status"], "failed")
        self.assertIn("401", out["reason"])
        self.assertNotIn("text", out)

    def test_markdown_shows_model_line_and_appendix(self):
        from bmsdou.report.markdown import render_markdown
        ok_meta = {"source": "s", "command": "c", "generated_at": "t", "version": "v",
                   "llm": {"status": "ok", "provider": "deepseek", "model": "deepseek-chat",
                           "findings": 31, "chars": 5, "text": "机理解释正文"}}
        md = render_markdown(self.result, ok_meta)
        self.assertIn("模型解释：deepseek / deepseek-chat", md)
        self.assertIn("附录 · 模型机理解释", md)
        self.assertIn("机理解释正文", md)
        skip_meta = dict(ok_meta, llm={"status": "skipped", "reason": "未检测到任何厂商 API Key"})
        md2 = render_markdown(self.result, skip_meta)
        self.assertIn("模型解释：跳过", md2)
        self.assertNotIn("附录 · 模型机理解释", md2)

    def test_pick_provider_without_env_returns_empty(self):
        import os
        from unittest import mock
        from bmsdou.agent.llm import pick_provider, missing_env_names
        envs = [PROVIDERS[p]["env"] for p in PROVIDERS]
        with mock.patch.dict(os.environ, {k: "" for k in envs}, clear=False):
            self.assertEqual(pick_provider(), "")
            self.assertEqual(len(missing_env_names()), len(PROVIDERS))


class PickProviderOrderTest(unittest.TestCase):
    def test_preferred_wins_when_configured(self):
        from unittest import mock
        from bmsdou.agent.llm import pick_provider
        with mock.patch("bmsdou.agent.llm.has_credentials",
                        side_effect=lambda p: p in ("deepseek", "qwen")):
            self.assertEqual(pick_provider("qwen"), "qwen")
            self.assertEqual(pick_provider(), "deepseek")
            self.assertEqual(pick_provider("glm"), "deepseek")


if __name__ == "__main__":
    unittest.main()
