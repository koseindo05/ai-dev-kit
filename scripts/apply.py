#!/usr/bin/env python3
"""ai-dev-kit の base/ を、プロジェクトに反映する。

使い方:
  python3 scripts/apply.py --kit <ai-dev-kit の場所> --project <プロジェクトの場所> --version v0.1.0
  python3 scripts/apply.py ... --check    # 書き換えずに、キット管理のファイルが一致しているかだけ確かめる

キットが管理するもの:
  .claude/rules/ai-kit/*.md          base/rules/*.md の写し
  .claude/hooks/ai-kit-guard.py      base/hooks/guard.py の写し
  .github/workflows/ai-kit-*.yml     base/workflows/ai-kit-*.yml の写し
  .claude/settings.json のフック登録  ai-kit-guard の1項目だけ（他の設定はそのまま）
  .ai-kit.toml の [kit] version       版の番号だけ（他はプロジェクトが管理）
Python 3.8 以上の標準ライブラリだけで動く。
"""
import argparse
import json
import re
import sys
from pathlib import Path

RULES_DIR = ".claude/rules/ai-kit"
HOOK_PATH = ".claude/hooks/ai-kit-guard.py"
WORKFLOWS_DIR = ".github/workflows"
SETTINGS_PATH = ".claude/settings.json"
CONFIG_PATH = ".ai-kit.toml"
HOOK_MARK = "ai-kit-guard.py"
HOOK_ENTRY = {
    "matcher": "Edit|Write|MultiEdit|NotebookEdit|Bash",
    "hooks": [{"type": "command", "command": 'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/ai-kit-guard.py"'}],
}


def planned_files(kit: Path):
    """キットが持たせたいファイル: {プロジェクト内のパス: 内容}"""
    files = {}
    for f in sorted((kit / "base" / "rules").glob("*.md")):
        files["{}/{}".format(RULES_DIR, f.name)] = f.read_text(encoding="utf-8")
    files[HOOK_PATH] = (kit / "base" / "hooks" / "guard.py").read_text(encoding="utf-8")
    for f in sorted((kit / "base" / "workflows").glob("ai-kit-*.yml")):
        files["{}/{}".format(WORKFLOWS_DIR, f.name)] = f.read_text(encoding="utf-8")
    return files


def stale_files(project: Path, planned):
    """キット管理の場所にあるが、今の版には無いファイル（消す対象）。"""
    stale = []
    rules = project / RULES_DIR
    if rules.is_dir():
        stale += [p for p in rules.glob("*.md") if "{}/{}".format(RULES_DIR, p.name) not in planned]
    wf = project / WORKFLOWS_DIR
    if wf.is_dir():
        stale += [p for p in wf.glob("ai-kit-*.yml") if "{}/{}".format(WORKFLOWS_DIR, p.name) not in planned]
    return stale


def merged_settings(project: Path):
    path = project / SETTINGS_PATH
    if path.exists():
        try:
            settings = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            sys.exit("エラー: {} が JSON として読めません（{}）。手で直してから、もう一度実行してください。".format(SETTINGS_PATH, e))
    else:
        settings = {}
    hooks = settings.setdefault("hooks", {})
    pre = [e for e in hooks.get("PreToolUse", [])
           if not any(HOOK_MARK in (h.get("command") or "") for h in e.get("hooks", []))]
    pre.append(HOOK_ENTRY)
    hooks["PreToolUse"] = pre
    return json.dumps(settings, ensure_ascii=False, indent=2) + "\n"


def merged_config(project: Path, kit: Path, version: str):
    path = project / CONFIG_PATH
    if not path.exists():
        text = (kit / "base" / "ai-kit.toml.example").read_text(encoding="utf-8")
    else:
        text = path.read_text(encoding="utf-8")
    out, section, done = [], None, False
    for line in text.splitlines(keepends=True):
        m = re.match(r"^\s*\[([^\]]+)\]", line)
        if m:
            section = m.group(1).strip()
        if section == "kit" and not done and re.match(r"^\s*version\s*=", line):
            line = 'version = "{}"\n'.format(version)
            done = True
        out.append(line)
    if not done:
        sys.exit("エラー: {} の [kit] に version の行がありません。".format(CONFIG_PATH))
    return "".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kit", required=True, type=Path)
    ap.add_argument("--project", required=True, type=Path)
    ap.add_argument("--version", required=True)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    kit, project = a.kit.resolve(), a.project.resolve()

    desired = planned_files(kit)
    desired[SETTINGS_PATH] = merged_settings(project)
    desired[CONFIG_PATH] = merged_config(project, kit, a.version)
    stale = stale_files(project, desired)

    changed = []
    for rel, content in desired.items():
        p = project / rel
        current = p.read_text(encoding="utf-8") if p.exists() else None
        if rel == SETTINGS_PATH and current is not None:
            # 書き方（字下げなど）の違いは無視して、中身で比べる
            if json.loads(current) == json.loads(content):
                continue
        if current != content:
            changed.append(rel)

    if a.check:
        # 版の番号は比べない（チェックは .ai-kit.toml に書いた版と比べるため、一致しているはず）
        problems = [r for r in changed if r != CONFIG_PATH] + [str(p.relative_to(project)) for p in stale]
        if problems:
            print("::error::キットが管理するファイルが、ai-dev-kit {} と違います:".format(a.version))
            for r in problems:
                print("  - " + r)
            print("キット管理のファイルは直接編集しないでください。変えたいときは ai-dev-kit 側を変えます。")
            sys.exit(1)
        print("OK: キット管理のファイルは ai-dev-kit {} と一致しています。".format(a.version))
        return

    for rel in changed:
        p = project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(desired[rel], encoding="utf-8")
        if rel == HOOK_PATH:
            p.chmod(0o755)
    for p in stale:
        p.unlink()
    if changed or stale:
        print("ai-dev-kit {} を反映しました:".format(a.version))
        for rel in changed:
            print("  更新  " + rel)
        for p in stale:
            print("  削除  " + str(p.relative_to(project)))
    else:
        print("変更はありません（すでに ai-dev-kit {} の内容です）。".format(a.version))


if __name__ == "__main__":
    main()
