# ai-dev-kit

AI に開発を任せるときの「共通の進め方」と「安全装置」をまとめたリポジトリです。
各プロジェクトは、ここで決めた内容を**コピーして持ち**、新しい版が出ると**更新の PR** が届きます。

方針は3つです。

1. **既製品を中心にする。** 開発の進め方や便利な仕組みは、出回っている良いものを選んで使う（`adopted.yml`）。
2. **自作するのは「AI を止める仕組み」だけ。** main に勝手に入れない、チェックを飛ばさない、秘密を Git に入れない。
3. **目利き役が週1回、最新情報を確認して提案する。** 決めるのは人間。

> このリポジトリは公開です。**どのプロジェクトの情報も書かない**でください（中身はルールと AI への指示だけ）。

---

## 中身

| 場所 | 役割 |
|---|---|
| `adopted.yml` | 採用台帳。使っている既製品・候補・見送ったもの、それぞれの理由 |
| `decisions.md` | 開発環境について決めたこと（1行ずつ） |
| `base/` | 各プロジェクトにコピーされる共通部分（ルール、保護フック、CI、更新の仕組み） |
| `scripts/apply.py` | `base/` をプロジェクトに反映する |
| `watcher/PROMPT.md` | 目利き役への指示 |
| `.github/workflows/` | 目利き役（週1）、採用の処理、版のリリース、このリポジトリ自身のチェック |
| `github/ruleset-main.json` | main を守る設定（GitHub の画面で読み込む） |

## プロジェクトに入るもの

| プロジェクト側のファイル | 管理するのは |
|---|---|
| `.ai-kit.toml` | **プロジェクト**（テストのコマンド、Git に入れてはいけない場所） |
| `.claude/rules/ai-kit/*.md` | キット（共通の進め方と安全のルール） |
| `.claude/hooks/ai-kit-guard.py` | キット（main への push・取り込み、保護ファイルの編集を止める） |
| `.claude/settings.json` のフック登録 | キット（他の設定はプロジェクトのまま） |
| `.github/workflows/ai-kit-*.yml` | キット（テスト・秘密情報のチェック、週1の更新確認） |

キットが管理するファイルは手で直さず、変えたいときは ai-dev-kit 側を直します（次の更新 PR で上書きされるため）。
`CLAUDE.md` などプロジェクトのファイルには触れません。食い違ったときは、プロダクトの話はプロジェクトの `CLAUDE.md`、安全の禁止事項はキットが優先です。

---

## 最初の設定（このリポジトリで一度だけ）

1. **Claude の GitHub App を入れる**：<https://github.com/apps/claude> から、このリポジトリに入れる。
2. **Claude の鍵を登録する**：Mac のターミナルで `claude setup-token` を実行し、出てきた値を
   GitHub の Settings → Secrets and variables → Actions に `CLAUDE_CODE_OAUTH_TOKEN` という名前で登録する。
   目利き役はあなたの Claude Pro の使用量を使います（週1回・差分だけなので少量）。
3. **main を守る**：Settings → Rules → Rulesets → New ruleset → Import a ruleset で `github/ruleset-main.json` を読み込む。
   （公開リポジトリなので無料で使えます）

## 更新の流れ

```
公式・既製品の更新
  ↓ 毎週月曜の朝、目利き役が確認（watcher.yml）
「週次レポート」と「提案」が Issue で届く
  ↓ 提案に「採用」とコメント（あなたのコメントだけに反応します）
目利き役が変更の PR を作る → あなたがマージ
  ↓ base/ か scripts/apply.py が変わっていれば、新しい版（例 v0.1.1）が自動で作られる（release.yml）
各プロジェクトに「キットを更新する PR」が届く（ai-kit-sync.yml）→ マージ
  （.github/workflows/ が変わる版は PR の代わりに Issue が届く → Claude Code に「ai-dev-kit を vX に更新して」と頼む）
```

見送るときは「不採用」とコメントすると、Issue が閉じて、同じ提案が繰り返されなくなります。

版の番号は自動では最後の数字だけ上がります。大きな変更で v0.2.0 などにしたいときは、Releases の画面から自分で作れば、次からはそこから数えます。

`.github/workflows/` のファイルを変える提案は、採用の処理（adopt）では PR を作れません（Claude の GitHub App にその権限がないため）。その場合は Claude Code のセッションで「#番号 の提案を実装して」と頼みます。

## プロジェクトへの導入

導入したいプロジェクトで Claude に「ai-dev-kit を導入して」と頼むと、`scripts/apply.py` を使って導入の PR を作ります。
導入後は、更新が週1回自動で確認されます。

## いまの制約

- **非公開リポジトリの main を GitHub の設定で守るには、有料の GitHub Pro が必要です。**
  それまでは、Claude Code のフック（`ai-kit-guard.py`）で、AI が main に push したり取り込んだりするのを止めます。
  フックは Claude Code の中だけで効き、人間の操作は止めません。
- vibe-claude（試用中）はプラグインなので、`.claude/` のファイルとは別に、各自のパソコンで入れます。入れ方は `adopted.yml` にあります。
