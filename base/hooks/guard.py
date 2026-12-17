#!/usr/bin/env python3
"""ai-kit-guard: Claude Code の PreToolUse フック（ai-dev-kit が管理。直接編集しないこと）。

止めるもの:
  - main / master への push、force push、--all / --mirror での push
  - PR のマージ・承認（gh pr merge / gh pr review --approve / merge API）
  - リポジトリの公開設定の変更・削除、main を守る設定の変更・削除
  - 秘密情報ファイルと、AI の安全設定・キット管理ファイルの書き換え

止めるときは終了コード 2 で終わり、理由を stderr に書く（Claude に伝わる）。
このフック自体が想定外のエラーになったときは、作業を止めずに終了コード 1 で警告だけ出す。
Python 3.8 以上の標準ライブラリだけで動く。
"""
import json
import os
import re
import shlex
import subprocess
import sys

PROTECTED_BRANCHES = {"main", "master"}
ENV_OK = {".env.example", ".env.sample", ".env.template"}


class Block(Exception):
    pass


def norm(path, root):
    """プロジェクトからの相対パス（区切りは /）にそろえる。"""
    path = (path or "").replace("\\", "/")
    root = (root or "").replace("\\", "/").rstrip("/")
    if root and path.startswith(root + "/"):
        path = path[len(root) + 1:]
    while path.startswith("./"):
        path = path[2:]
    return path


def protected_reason(path, root):
    """書き換えてはいけないファイルなら理由を返す。"""
    rel = norm(path, root)
    base = rel.rsplit("/", 1)[-1]
    if base not in ENV_OK and (base == ".env" or base.startswith(".env.")):
        return "秘密情報のファイル"
    if re.search(r"(^|/)\.claude/settings(\.local)?\.json$", rel):
        return "AI の安全設定"
    if re.search(r"(^|/)\.claude/hooks/", rel):
        return "AI の安全設定"
    if re.search(r"(^|/)\.claude/rules/ai-kit/", rel):
        return "ai-dev-kit が管理するファイル"
    if re.search(r"(^|/)\.github/workflows/ai-kit-[^/]*$", rel):
        return "ai-dev-kit が管理するファイル"
    return None


def check_edit(tool_input, root):
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    reason = protected_reason(path, root)
    if reason:
        raise Block("{} は{}なので、Claude は書き換えません。変更が必要なら、作業を止めて開発者に伝えてください。"
                    "（ai-dev-kit が管理するファイルは、ai-dev-kit 側で変えます）".format(norm(path, root), reason))


def split_segments(command):
    """; && || | 改行 で区切った、ひとつひとつのコマンドに分ける（おおまかな分割）。"""
    return [s for s in re.split(r"\|\||&&|[;|\n]", command) if s.strip()]


def tokens_of(segment):
    try:
        toks = shlex.split(segment, comments=True)
    except ValueError:
        toks = segment.split()
    # 先頭の環境変数の指定や sudo / env / command を飛ばす
    while toks and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0]) or toks[0] in ("sudo", "env", "command", "exec", "time")):
        toks = toks[1:]
    return toks


def current_branch(cwd):
    try:
        out = subprocess.run(["git", "-C", cwd or ".", "rev-parse", "--abbrev-ref", "HEAD"],
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip() if out.returncode == 0 else ""
    except Exception:
        return ""


def ref_target(refspec):
    """refspec から push 先のブランチ名を取り出す。"""
    spec = refspec.lstrip("+")
    dst = spec.split(":", 1)[1] if ":" in spec else spec
    if dst.startswith("refs/heads/"):
        dst = dst[len("refs/heads/"):]
    return dst


def check_git_push(args, cwd):
    """args は 'push' より後ろの引数。"""
    positional = []
    skip_next = False
    for a in args:
        if skip_next:
            skip_next = False
            continue
        if a in ("-o", "--push-option", "--repo", "--receive-pack", "--exec"):
            skip_next = True
            continue
        if a in ("-f", "--force", "--mirror", "--all", "--force-if-includes") or a.startswith("--force-with-lease"):
            raise Block("force push や、まとめての push（{}）は Claude はしません。".format(a))
        if re.match(r"^-[a-zA-Z]*f[a-zA-Z]*$", a):
            raise Block("force push（{}）は Claude はしません。".format(a))
        if a in ("-d", "--delete"):
            # 削除する対象が main かどうかは下の refspec で判定する
            continue
        if a.startswith("-"):
            continue
        positional.append(a)
    refspecs = positional[1:]
    for spec in refspecs:
        if spec.startswith("+"):
            raise Block("force push（{}）は Claude はしません。".format(spec))
        target = ref_target(spec)
        if target == "HEAD":
            target = current_branch(cwd)
        if target in PROTECTED_BRANCHES:
            raise Block("main への push は Claude はしません。作業ブランチに push して、PR を作ってください。")
    if not refspecs and current_branch(cwd) in PROTECTED_BRANCHES:
        raise Block("いまのブランチが main なので push しません。作業ブランチを作って、そこに push してください。")


def check_command(command, cwd, root):
    for segment in split_segments(command):
        toks = tokens_of(segment)
        if not toks:
            continue
        prog = os.path.basename(toks[0])

        if prog == "git":
            i = 1
            while i < len(toks) and toks[i].startswith("-"):
                i += 2 if toks[i] in ("-C", "-c", "--git-dir", "--work-tree") else 1
            if i < len(toks) and toks[i] == "push":
                check_git_push(toks[i + 1:], cwd)

        if prog == "gh" and len(toks) >= 3:
            sub = toks[1:3]
            if sub == ["pr", "merge"]:
                raise Block("PR の取り込み（マージ）は開発者がします。Claude はしません。")
            if sub == ["pr", "review"] and any(t in ("--approve", "-a") for t in toks):
                raise Block("PR の承認は開発者がします。Claude はしません。")
            if sub == ["repo", "delete"]:
                raise Block("リポジトリの削除は戻せない操作なので、Claude はしません。")
            if sub == ["repo", "edit"] and any(t.startswith("--visibility") for t in toks):
                raise Block("リポジトリの公開設定の変更は、Claude はしません。")
            if toks[1] == "api":
                joined = " ".join(toks)
                method = "GET"
                for j, t in enumerate(toks):
                    if t in ("-X", "--method") and j + 1 < len(toks):
                        method = toks[j + 1].upper()
                    elif t.startswith("--method="):
                        method = t.split("=", 1)[1].upper()
                if re.search(r"/pulls/\d+/merge", joined) and method != "GET":
                    raise Block("PR の取り込み（マージ）は開発者がします。Claude はしません。")
                if re.search(r"/(rulesets|protection)\b", joined) and method != "GET":
                    raise Block("main を守る設定の変更は、Claude はしません。")

        # シェル経由での保護ファイルの書き換え（リダイレクト、sed -i、cp/mv/rm など）。読むだけの操作は止めない。
        for t in write_targets(prog, toks, segment):
            reason = protected_reason(t, root)
            if reason:
                raise Block("{} は{}なので、Claude は書き換えません。変更が必要なら、作業を止めて開発者に伝えてください。".format(norm(t, root), reason))


def write_targets(prog, toks, segment):
    """このコマンドが書き換える（または消す）ファイルの候補を返す。"""
    targets = re.findall(r">>?\s*([^\s;&|>]+)", segment)  # リダイレクト先
    args = [t for t in toks[1:] if not t.startswith("-")]
    if prog in ("rm", "truncate", "chmod", "tee", "mv"):
        targets += args  # mv は移動元も消えるので両方
    elif prog in ("cp", "install", "ln") and args:
        targets.append(args[-1])  # コピー先だけ
    elif prog == "dd":
        targets += [t[3:] for t in toks if t.startswith("of=")]
    elif prog == "sed" and any(t.startswith("-i") or t == "--in-place" for t in toks):
        targets += args
    return targets


def main():
    data = json.load(sys.stdin)
    tool = data.get("tool_name", "")
    tool_input = data.get("tool_input") or {}
    cwd = data.get("cwd") or os.getcwd()
    root = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    try:
        if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            check_edit(tool_input, root)
        elif tool == "Bash":
            check_command(tool_input.get("command", ""), cwd, root)
    except Block as e:
        sys.stderr.write("ai-kit-guard: " + str(e) + "\n")
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # フックの不具合で作業全体を止めない
        sys.stderr.write("ai-kit-guard: 確認中にエラーが起きました（作業は止めていません）: {}\n".format(e))
        sys.exit(1)
