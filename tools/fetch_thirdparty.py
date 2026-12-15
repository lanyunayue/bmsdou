#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""拉取第三方开源 .eprj3 工程（泛化验证样本）。

为什么不直接把样本放进仓库：第三方工程是独立许可证（EthBridge_Hardware 为
GPL-3.0），打包进本仓库会把它的许可证传染到整个分发物。这里只固定一个
repo + commit + 路径清单，评审用一条命令即可拉回同一份文件、核对 SHA。

用法：
    python tools/fetch_thirdparty.py                 # 拉默认样本 EthBridge_Hardware
    python tools/fetch_thirdparty.py --dest thirdparty
    python tools/fetch_thirdparty.py --list

认证：优先用环境变量 GITHUB_TOKEN；没有就试 `gh auth token`（本机已登录时）；
都没有则匿名访问 api.github.com（有速率限制，样本很小够用）。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)

SAMPLES = {
    "EthBridge_Hardware": {
        "repo": "BaLuoBiYa/EthBridge_Hardware",
        "commit": "54383f70f798db5c9a063fa0b302e47e18b02ad7",   # 固定 commit，可复现
        "license": "GPL-3.0",
        "url": "https://github.com/BaLuoBiYa/EthBridge_Hardware",
        "description": "EtherCAT 桥接板（第三方开源硬件，6 页原理图）",
        "include": ["sch/", "pcb/", "doc/", "EthBridge.eprj3", "readme.md",
                    "eprj3-intro.md", "LICENSE"],
        "entry": "EthBridge.eprj3",
    },
}


def _token() -> str:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if tok:
        return tok
    try:
        out = subprocess.check_output(["gh", "auth", "token"], stderr=subprocess.DEVNULL)
        return out.decode().strip()
    except Exception:
        return ""


def _api(path: str, token: str) -> dict:
    req = urllib.request.Request("https://api.github.com" + path)
    req.add_header("Accept", "application/vnd.github+json")
    if token:
        req.add_header("Authorization", "Bearer %s" % token)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _wanted(path: str, include: list[str]) -> bool:
    for pref in include:
        if pref.endswith("/"):
            if path.startswith(pref):
                return True
        elif path == pref:
            return True
    return False


def fetch(name: str, dest_root: str) -> int:
    sp = SAMPLES[name]
    token = _token()
    tree = _api("/repos/%s/git/trees/%s?recursive=1" % (sp["repo"], sp["commit"]), token)
    if tree.get("truncated"):
        print("警告：仓库文件树被截断（文件过多），只拉取已返回部分")
    files = [e for e in tree.get("tree", [])
             if e.get("type") == "blob" and _wanted(e["path"], sp["include"])]
    dest = os.path.join(dest_root, name)
    print("拉取 %s @%s（%d 个文件，%s）" % (sp["repo"], sp["commit"][:7], len(files), sp["license"]))
    got = 0
    for e in files:
        target = os.path.join(dest, e["path"])
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.isfile(target) and os.path.getsize(target) == e.get("size"):
            got += 1
            continue
        blob = _api("/repos/%s/git/blobs/%s" % (sp["repo"], e["sha"]), token)
        data = base64.b64decode(blob["content"])
        with open(target, "wb") as f:
            f.write(data)
        got += 1
        print("  ok %8d  %s" % (len(data), e["path"]))
    with open(os.path.join(dest, "SOURCE.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"repo": sp["repo"], "commit": sp["commit"], "license": sp["license"],
                   "url": sp["url"], "description": sp["description"]},
                  f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("完成：%s（%d 个文件）→ %s" % (name, got, dest))
    print("入口：%s" % os.path.join(dest, sp["entry"]))
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("name", nargs="?", default="EthBridge_Hardware")
    ap.add_argument("--dest", default=os.path.join(_ROOT, "thirdparty"))
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)
    if args.list:
        for k, v in SAMPLES.items():
            print(k, v["repo"], v["commit"][:7], v["license"], "—", v["description"])
        return 0
    if args.name not in SAMPLES:
        print("未知样本：%s（可选：%s）" % (args.name, ", ".join(SAMPLES)))
        return 2
    return fetch(args.name, args.dest)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
