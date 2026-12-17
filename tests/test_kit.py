"""ai-dev-kit のテスト（フックと反映スクリプト）。python3 -m unittest discover -s tests"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
GUARD = KIT / "base" / "hooks" / "guard.py"
APPLY = KIT / "scripts" / "apply.py"


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        git(self.tmp, "init", "-q", "-b", "feature")
        git(self.tmp, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "init")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_guard(self, tool, tool_input):
        data = {"tool_name": tool, "tool_input": tool_input, "cwd": str(self.tmp)}
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.tmp))
        p = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(data), capture_output=True, text=True, env=env)
        return p.returncode

    def bash(self, cmd):
        return self.run_guard("Bash", {"command": cmd})

    def edit(self, path):
        return self.run_guard("Edit", {"file_path": str(self.tmp / path)})

    def test_push_to_main_is_blocked(self):
        for cmd in ["git push origin main", "git push origin HEAD:main", "git push origin feature:refs/heads/main",
                    "git push origin :main", "git push --force origin feature", "git push -f",
                    "git push origin +feature", "git push --all origin", "git push --force-with-lease origin feature",
                    "cd x && git push origin main", "git -C . push origin master", "git push -uf origin feature"]:
            self.assertEqual(self.bash(cmd), 2, cmd)

    def test_push_to_feature_is_allowed(self):
        for cmd in ["git push origin feature", "git push -u origin feature", "git push", "git push origin",
                    "git push origin HEAD", "git status && git push origin feature", "git push --follow-tags origin feature"]:
            self.assertEqual(self.bash(cmd), 0, cmd)

    def test_bare_push_on_main_is_blocked(self):
        git(self.tmp, "checkout", "-q", "-b", "main")
        self.assertEqual(self.bash("git push"), 2)
        self.assertEqual(self.bash("git push origin HEAD"), 2)

    def test_merge_and_settings_changes_are_blocked(self):
        for cmd in ["gh pr merge 3 --squash", "gh pr review 3 --approve", "gh repo delete x --yes",
                    "gh repo edit --visibility public", "gh api -X PUT repos/o/r/pulls/3/merge",
                    "gh api --method DELETE repos/o/r/rulesets/1"]:
            self.assertEqual(self.bash(cmd), 2, cmd)
        for cmd in ["gh pr create --fill", "gh pr view 3", "gh api repos/o/r/rulesets"]:
            self.assertEqual(self.bash(cmd), 0, cmd)

    def test_protected_files_cannot_be_edited(self):
        for path in [".env", ".env.local", ".claude/settings.json", ".claude/settings.local.json",
                     ".claude/hooks/ai-kit-guard.py", ".claude/rules/ai-kit/safety.md", ".github/workflows/ai-kit-ci.yml"]:
            self.assertEqual(self.edit(path), 2, path)
        for path in [".env.example", "app.py", "CLAUDE.md", ".claude/rules/mine.md", ".github/workflows/other.yml", ".ai-kit.toml"]:
            self.assertEqual(self.edit(path), 0, path)

    def test_shell_writes_to_protected_files_are_blocked(self):
        for cmd in ["echo x > .env", "echo '{}' > .claude/settings.json", "rm .claude/hooks/ai-kit-guard.py",
                    "sed -i 's/a/b/' .claude/rules/ai-kit/git.md", "cp /tmp/x .github/workflows/ai-kit-ci.yml",
                    "mv .claude/settings.json /tmp/"]:
            self.assertEqual(self.bash(cmd), 2, cmd)
        for cmd in ["cat .claude/settings.json", "cat .env.example > /tmp/x", "cp .claude/settings.json /tmp/backup",
                    "uv run pytest 2>&1 | tail -5", "python3 scripts/apply.py --kit k --project . --version v1"]:
            self.assertEqual(self.bash(cmd), 0, cmd)


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.proj = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.proj, ignore_errors=True)

    def apply(self, *extra, version="v0.1.0"):
        return subprocess.run([sys.executable, str(APPLY), "--kit", str(KIT), "--project", str(self.proj),
                               "--version", version, *extra], capture_output=True, text=True)

    def test_fresh_install_then_check(self):
        self.assertEqual(self.apply().returncode, 0)
        for rel in [".claude/rules/ai-kit/safety.md", ".claude/hooks/ai-kit-guard.py",
                    ".github/workflows/ai-kit-ci.yml", ".github/workflows/ai-kit-sync.yml", ".ai-kit.toml"]:
            self.assertTrue((self.proj / rel).exists(), rel)
        settings = json.loads((self.proj / ".claude/settings.json").read_text())
        self.assertEqual(len(settings["hooks"]["PreToolUse"]), 1)
        self.assertEqual(self.apply("--check").returncode, 0)
        self.assertIn("変更はありません", self.apply().stdout)

    def test_existing_settings_are_kept_and_hook_not_duplicated(self):
        (self.proj / ".claude").mkdir()
        (self.proj / ".claude/settings.json").write_text(json.dumps({
            "permissions": {"deny": ["Read(/.env)"]},
            "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "my-hook"}]}]},
        }))
        self.apply()
        self.apply()
        settings = json.loads((self.proj / ".claude/settings.json").read_text())
        self.assertEqual(settings["permissions"]["deny"], ["Read(/.env)"])
        commands = [h["command"] for e in settings["hooks"]["PreToolUse"] for h in e["hooks"]]
        self.assertEqual(commands.count("my-hook"), 1)
        self.assertEqual(sum("ai-kit-guard.py" in c for c in commands), 1)

    def test_check_detects_edits_and_stale_files(self):
        self.apply()
        (self.proj / ".claude/rules/ai-kit/safety.md").write_text("ゆるめた\n")
        self.assertEqual(self.apply("--check").returncode, 1)
        self.apply()
        (self.proj / ".github/workflows/ai-kit-old.yml").write_text("name: old\n")
        self.assertEqual(self.apply("--check").returncode, 1)
        self.apply()
        self.assertFalse((self.proj / ".github/workflows/ai-kit-old.yml").exists())

    def test_version_updates_only_the_kit_section(self):
        (self.proj / ".ai-kit.toml").write_text(
            '[kit]\nrepo = "x"\nversion = "v0.1.0"\n\n[ci]\ntest = "pytest"\nversion = "keep"\n')
        self.apply(version="v0.2.0")
        text = (self.proj / ".ai-kit.toml").read_text()
        self.assertIn('[kit]\nrepo = "x"\nversion = "v0.2.0"', text)
        self.assertIn('version = "keep"', text)
        self.assertIn('test = "pytest"', text)


if __name__ == "__main__":
    unittest.main()
