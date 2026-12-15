# -*- coding: utf-8 -*-
"""经 GitHub API replay 本地 commit 到远程（git CONNECT 被代理拦时的兜底）。

用 GitHub Git Data API 逐个复刻本地尚未推送的 commit：每个 commit 的树按该
commit 快照构建，parent 链、作者、时间、message 全部保留，远程得到与本地
一致的提交历史（不是把文件揉成一个 commit）。

前置：本地 HEAD 的祖先必须已经在远程（脚本会校验 base sha）。
认证：gh CLI 的 token（不落盘）。
用法：python tools/push_via_api.py [--dry-run]
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
import urllib.request

OWNER, REPO, BRANCH = "lanyunayue", "bmsdou", "main"
API = "https://api.github.com"
TOKEN = subprocess.check_output(["gh", "auth", "token"], text=True).strip()


def api(method: str, path: str, payload=None):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        API + path, data=data, method=method,
        headers={"Authorization": "Bearer %s" % TOKEN,
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28",
                 "Content-Type": "application/json",
                 "User-Agent": "bmsdou-push-via-api"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.load(resp)


def git(*args: str) -> str:
    return subprocess.check_output(["git"] + list(args), cwd=_REPO, text=True).strip()


import os  # noqa: E402
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv) -> int:
    dry = "--dry-run" in argv
    remote_ref = api("GET", "/repos/%s/%s/git/ref/heads/%s" % (OWNER, REPO, BRANCH))
    remote_sha = remote_ref["object"]["sha"]
    local_head = git("rev-parse", "HEAD")
    print("远程 %s HEAD = %s" % (BRANCH, remote_sha))
    print("本地 HEAD       = %s" % local_head)

    # --reset-base <sha>：把远程分支指针强制移回指定 base（修复误推时用）。
    if "--reset-base" in argv:
        target = argv[argv.index("--reset-base") + 1]
        if dry:
            print("[dry-run] 将远程 %s 重置为 %s" % (BRANCH, target))
            return 0
        api("PATCH", "/repos/%s/%s/git/refs/heads/%s" % (OWNER, REPO, BRANCH),
            {"sha": target, "force": True})
        print("远程 %s 已强制重置为 %s" % (BRANCH, target))
        return 0

    # base：默认远程 SHA；若远程 SHA 是 API replay 生成的（不在本地对象库），
    # 用 --base 指定本地对应的 commit（内容与远程一致），绕过祖先检查。
    base_local = argv[argv.index("--base") + 1] if "--base" in argv else remote_sha
    pending = git("rev-list", "--reverse", "%s..HEAD" % base_local).split()
    if not pending:
        print("无待推送 commit")
        return 0
    print("待推送 %d 个 commit：" % len(pending))
    for c in pending:
        print("  ", git("show", "-s", "--format='%h %s'", c))

    # 校验 base：本地 HEAD 必须包含 base_local（祖先关系）。
    # 用了 --base 时跳过远程 SHA 检查——远程 SHA 是上次 API replay 生成的，
    # 内容等于 base_local 但对象不在本地库。
    if "--base" not in argv and subprocess.run(
            ["git", "merge-base", "--is-ancestor", remote_sha, local_head],
            cwd=_REPO).returncode != 0:
        print("错误：远程 HEAD 不是本地 HEAD 的祖先，存在分叉，需先人工处理")
        return 2

    if dry:
        print("[dry-run] 不执行写入")
        return 0

    # 以远程当前 commit 的 tree 为基础，逐个 replay
    base_commit = api("GET", "/repos/%s/%s/git/commits/%s" % (OWNER, REPO, remote_sha))
    parent_sha = remote_sha
    base_tree_sha = base_commit["tree"]["sha"]

    for c in pending:
        msg = git("show", "-s", "--format=%B", c)
        author_name = git("show", "-s", "--format=%an", c)
        author_email = git("show", "-s", "--format=%ae", c)
        author_date = git("show", "-s", "--format=%aI", c)
        changed = git("diff-tree", "--no-commit-id", "--name-status", "-r", c).splitlines()

        tree_items = []
        for line in changed:
            parts = line.split("\t")
            status, path = parts[0], parts[-1]
            if status.startswith("D"):
                tree_items.append({"path": path, "mode": "100644",
                                   "type": "blob", "sha": None})
                continue
            # 必须用原始字节 + base64：UTF-8 文本直传会因编码/换行差异产生错 blob。
            raw = subprocess.check_output(
                ["git", "show", "%s:%s" % (c, path)], cwd=_REPO)
            created = api("POST", "/repos/%s/%s/git/blobs" % (OWNER, REPO), {
                "content": base64.b64encode(raw).decode("ascii"),
                "encoding": "base64"})
            tree_items.append({"path": path, "mode": "100644",
                               "type": "blob", "sha": created["sha"]})

        # 删除项在 Git Data API 里用 sha=None 表示
        non_deletes = [i for i in tree_items if i["sha"]]
        deletes = [{"path": i["path"], "mode": i["mode"], "type": "blob", "sha": None}
                   for i in tree_items if not i["sha"]]
        new_tree = api("POST", "/repos/%s/%s/git/trees" % (OWNER, REPO), {
            "base_tree": base_tree_sha, "tree": non_deletes + deletes})
        base_tree_sha = new_tree["sha"]

        new_commit = api("POST", "/repos/%s/%s/git/commits" % (OWNER, REPO), {
            "message": msg,
            "tree": new_tree["sha"],
            "parents": [parent_sha],
            "author": {"name": author_name, "email": author_email, "date": author_date},
            "committer": {"name": author_name, "email": author_email, "date": author_date},
        })
        parent_sha = new_commit["sha"]
        print("replay %s -> %s" % (c[:8], new_commit["sha"][:8]))

    # 移动分支指针
    api("PATCH", "/repos/%s/%s/git/refs/heads/%s" % (OWNER, REPO, BRANCH),
        {"sha": parent_sha, "force": False})
    final = api("GET", "/repos/%s/%s/git/ref/heads/%s" % (OWNER, REPO, BRANCH))
    print("远程 %s 现为 %s" % (BRANCH, final["object"]["sha"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
