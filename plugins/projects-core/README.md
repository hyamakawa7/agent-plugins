# projects-core

ローカルの Claude Code では、リポジトリに置いた指示（`AGENTS.md`・`CLAUDE.md`）と skill・hook がそのまま使える。Claude Projects ではそのままでは使えず、プロジェクト指示は設定画面か会話で書き換え、skill・hook は plugin にして claude.ai に入れる必要がある。

`projects-core` は、自分の GitHub の設定リポジトリ1つに置いた指示と plugin（skill・hook・output style）を、Claude Projects の全プロジェクトとスレッドに自動で適用し続ける plugin である。

## Claude Projects で起きること

`projects-core` を入れない Claude Projects では、次のことが起きる。

- 複数のプロジェクトで同じプロジェクト指示を使うと、設定画面で1つずつ貼り直すことになり、漏れや食い違いが出る。変更の履歴も残らない。
- プロジェクト指示の上限（UTF-8 で 16,000 バイト）を超えているかは、書き込むまで分からない。
- スレッドの途中で設定リポジトリのプロジェクト指示や skill を変えても、そのスレッドには変更が届かない。
- compact の後に、プロジェクト指示と読んだ skill の中身が要約に置き換わり、書き方などのルールが落ちる。
- プロセスの再開をはさんだ compact では、Claude Code の不具合で、Skill ツールで呼んだ skill の中身が付け直されないことがある。

**入れる前のプロジェクト指示の書き換え**

![入れる前のプロジェクト指示の書き換え](images/problem-before.svg)

プロジェクトごとに設定画面で直接書くかコーディネーターに頼むしかなく、①変更の履歴が残らない、②共通部分の写し漏れと食い違い、③書き込むまで気付けない 16,000 バイトの上限が起きる。

**入れた後のプロジェクト指示の適用**

![入れた後のプロジェクト指示の適用](images/solution-after.svg)

設定リポジトリの `main` にある `AGENTS.md` を `projects-core` が毎時つないで上限を確かめ、変わったプロジェクトのコーディネーターへ置き換えを頼む。各プロジェクトの指示は `main` の同じ commit の内容にそろう。

## 適用の3つの経路

設定リポジトリの `main` の内容は、次の3つの経路でスレッドまで届く。

**設定リポジトリの main からスレッドまでの3つの経路**

![設定リポジトリの main からスレッドまでの3つの経路](images/update-delivery.svg)

1. `AGENTS.md`：毎時の同期でパス上の `AGENTS.md` をつなぎ、変わったときだけプロジェクト指示を置き換える。初期設定（skill `config-sync`）をしたプロジェクトだけで動く。
2. `plugins/` の skill・hook・output style：設定リポジトリを claude.ai に marketplace として足すと、`main` が変わるたびに claude.ai が新しいバージョンを作り、全プロジェクトの次に始まるスレッドから使える。この経路は claude.ai の marketplace の仕組みであり、`projects-core` のコードは関わらない。
3. スレッドの途中の変更と compact：`projects-core` の hook が、スレッドの途中で変わったプロジェクト指示と読んだ skill の中身、compact で要約に置き換わった中身を、そのスレッドに入れ直す。初期設定をしていないプロジェクトや、claude.ai のプロジェクトを使わない Claude Code でも動く。

## 入れ方

### 必要な環境

- Claude Projects が使える Claude のアカウント（個人プランでも使える）
- クラウドの環境（Default でよい）。hook は `python3`（3.9 以上）を使う
- GitHub

### 手順

1.  公開のひな形リポジトリ [`u-ichi/projects-core-config-template`](https://github.com/u-ichi/projects-core-config-template)（GitHub の template repository）を開き、「Use this template」から自分の private リポジトリを作る。public リポジトリの fork は private にできないため、fork では作らない。
2.  Claude の設定（<a href="https://claude.ai/customize/plugins" target="_blank" rel="noopener noreferrer">https://claude.ai/customize/plugins</a>）で marketplace `u-ichi/agent-plugins` を足し、`projects-core` を入れる。
3.  同じ <a href="https://claude.ai/customize/plugins" target="_blank" rel="noopener noreferrer">https://claude.ai/customize/plugins</a> で、手順 1 で作った自分の設定リポジトリを marketplace として足し、自分の plugin を入れる。
4.  Claude Project の Repositories に、手順 1 で作った自分の設定リポジトリを入れる。対象のリポジトリには Claude GitHub App が入っている必要がある。
5.  project chat で「skill『config-sync』の『新しいプロジェクトに入れる』に従って初期設定して」と頼む。初期設定ではプロジェクトのディレクトリ（例：`projects/acme/web`）と Claude Project の対応が決まり、設定リポジトリ名が記録され、最初の反映と毎時の定期実行が作られる。

手順 2 の後は、手順 5 の初期設定の前でも、経路3の hook がすべてのスレッドで動く。

## 設定リポジトリに指示と plugin を置く

指示の中身はすべて各自の設定リポジトリに書く。`projects-core` は中身を1行も持たず、設定リポジトリの内容を読んで組み立て、プロジェクト指示とスレッドに入れる仕組みだけを受け持つ。

**plugin と設定リポジトリの受け持ち**

![plugin と設定リポジトリの受け持ち](images/responsibilities.svg)

ひな形から作った自分の private 設定リポジトリ1つに、各段の指示と設定（`AGENTS.md`・`settings.md`）と、自分の plugin（`.claude-plugin/marketplace.json`・`plugins/<plugin>/`）を並べて置く。

**設定リポジトリ1つから指示と plugin が届く2つの経路**

![設定リポジトリ1つから指示と plugin が届く2つの経路](images/config-delivery-paths.svg)

プロジェクト指示は毎時の同期で、skill・hook・output style は marketplace の同期で全プロジェクトに届く。

**plugin の中身とセッションでの動き**

![plugin の中身とセッションでの動き](images/plugin-contents.svg)

`skills/<名前>/SKILL.md`、`hooks/hooks.json`、`output-styles/<名前>.md`、`tools/` を1つの plugin に並べて置くと、それぞれ異なる仕組みでセッションに効く。

- **plugin の名前の決め方**：`~/.claude/plugins/synced/` の下のフォルダ名は plugin の名前になり、skill や hook は `ls -td ~/.claude/plugins/synced/*/<plugin>*/...` のように名前で自分のフォルダを探す。そのため、名前は有効にしているすべての marketplace の plugin の中で重ならず、ほかの plugin の名前の先頭部分にもならないようにする。`plugin` や `skill` のような種類の語や汎用の語は使わず、何をするかを表す名前にする。
- **plugin のフォルダと世代**：同期された plugin のフォルダは `manifest.json` の `generation` に合わせて `<plugin>`（`generation` が無いか 1）か `<plugin>~g<世代>` になり、前の世代のフォルダが残ることがある。今のフォルダは `manifest.json` の `generation` で決まる（`projects-core` の hook もこの規則で今のフォルダを選ぶ）。

**共通の仕組みと各自の設定リポジトリの境界**

![共通の仕組みと各自の設定リポジトリの境界](images/shared-vs-own-boundary.svg)

公開の `projects-core` とひな形は、指示の同期、16,000 バイトの確認、スレッドへの適用、ひな形の CI の確認を受け持つ。各自の設定リポジトリは、運用ルールの指示と自分の skill・hook・output style を受け持つ。

## 多段の指示の組み立て

設定リポジトリでは、ルートの `AGENTS.md`、まとまりの段の `projects/<まとまり>/AGENTS.md`、プロジェクトの段の `projects/<まとまり>/<プロジェクト>/AGENTS.md` のように、階層ごとに指示を分けて置く。同期の時に `projects-core reflect` がパス上の `AGENTS.md` を上から順につなぎ、1つのプロジェクト指示へ組み立てる。

**3段の AGENTS.md から1つのプロジェクト指示を作る流れ**

![3段の AGENTS.md から1つのプロジェクト指示を作る流れ](images/hierarchy-assembly.svg)

ルートから対象プロジェクトまでの `AGENTS.md` を上から順につなぎ、末尾に `原文:` 行を付けて1つのプロジェクト指示にする。

`projects-core reflect` は連結した本文の末尾に `原文: <owner>/<repo>@<短い SHA>（AGENTS.md + projects/<まとまり>/AGENTS.md + projects/<まとまり>/<プロジェクト>/AGENTS.md）` の1行（`原文:` 行）を付ける。途中の段に `AGENTS.md` が無ければその段を飛ばしてつなぐ。まとまりの段は任意であり、まとまり無しで `projects/<プロジェクト>/` に直接置いてもよい。

つないだ全文が UTF-8 で 16,000 バイトを超えたときはプロジェクト指示へ入れず、上限を超えたことをコーディネーターへ知らせる。

ファイルの名前と書式、「深い階層ほど個別」という考え方は `AGENTS.md` の標準どおりであり、この plugin が無くても Claude Code や Codex でそのまま読める。一方で、`projects/` の下の1ディレクトリを1つの Claude Project に対応させること、パス上の `AGENTS.md` を上から順に足し合わせて1つのプロジェクト指示にすること、末尾に `原文:` 行を付けること、各段の `settings.md` は `projects-core` 独自の決まりである。

## 設定リポジトリの構成

設定リポジトリのファイル構成は `AGENTS.md` の慣習に沿っており、標準の形と `projects-core` 独自の決まりが分かれている。`AGENTS.md` は Codex など複数のエージェントが読む指示ファイルの慣習で、リポジトリのルートに置き、下のディレクトリに置いた物ほどそのディレクトリに固有の指示になる。`CLAUDE.md` の `@AGENTS.md` は Claude Code のファイル取り込みの書き方であり、どちらもこの plugin が無くてもそのまま読める。

**設定リポジトリのディレクトリ構成と標準・独自の区別**

![設定リポジトリのディレクトリ構成と標準・独自の区別](images/repo-tree.svg)

`AGENTS.md`、`CLAUDE.md`、`.claude-plugin/marketplace.json`、`plugins/<plugin>/` は標準の形のまま置き、`projects/` の対応付けと各段の `settings.md` だけをこの plugin 独自に定める。

まとまりの段は任意であり、まとまり無しで `projects/<プロジェクト>/` に直接置いてもよい。各パスの標準・独自の区別と役割は次のとおり。

| パス                                             | 標準か独自か                               | 役割                                                                                                              |
|--------------------------------------------------|--------------------------------------------|-------------------------------------------------------------------------------------------------------------------|
| `AGENTS.md`                                      | 標準の形                                   | 一番上の段。全プロジェクト共通の指示。このリポジトリ自身で作業するときのルールもここに書く。                      |
| `CLAUDE.md`                                      | 標準の形（Claude Code の import の書き方） | 中身は `@AGENTS.md` の1行。Claude Code で開いたときに `AGENTS.md` を読ませるために置く。                          |
| `settings.md`                                    | 独自                                       | 一番上の段の設定。全プロジェクト共通の設定があれば書く。                                                          |
| `.claude-plugin/marketplace.json`                | 標準の形（Claude Code の plugin marketplace） | 設定リポジトリを marketplace として登録するための定義ファイル。自分の plugin の一覧を書く。                    |
| `plugins/<plugin>/`                              | 標準の形（Claude Code の plugin）          | 自分の plugin を置くディレクトリ。中に `skills/`、`hooks/hooks.json`、`output-styles/`、`tools/` を置く。         |
| `projects/`                                      | 独自                                       | プロジェクトを置くディレクトリ。                                                                                  |
| `projects/<まとまり>/AGENTS.md`                  | 標準の形                                   | まとまり（例：会社や製品）の段の指示。そのまとまりの下のすべてのプロジェクトに効く。                              |
| `projects/<まとまり>/CLAUDE.md`                  | 標準の形（Claude Code の import の書き方） | 中身は `@AGENTS.md` の1行。Claude Code で開いたときにその段の `AGENTS.md` を読ませる。                            |
| `projects/<まとまり>/settings.md`                | 独自                                       | まとまりの段の設定。そのまとまりの下のすべてのプロジェクトに共通する設定があれば書く。                            |
| `projects/<まとまり>/<プロジェクト>/`            | 独自                                       | 1つの Claude Project に対応するディレクトリ。初期設定で Claude Project とこのディレクトリの対応を決めて記録する。 |
| `projects/<まとまり>/<プロジェクト>/AGENTS.md`   | 標準の形                                   | そのプロジェクト固有の指示。無ければ上位の段の `AGENTS.md` だけが使われる。                                       |
| `projects/<まとまり>/<プロジェクト>/CLAUDE.md`   | 標準の形（Claude Code の import の書き方） | 中身は `@AGENTS.md` の1行。Claude Code で開いたときにその段の `AGENTS.md` を読ませる。                            |
| `projects/<まとまり>/<プロジェクト>/settings.md` | 独自                                       | そのプロジェクト固有の設定。リポジトリ、モデル、定期実行などを書く。                                              |

ひな形リポジトリ [`u-ichi/projects-core-config-template`](https://github.com/u-ichi/projects-core-config-template) には、最小のルートの `AGENTS.md` と `CLAUDE.md`、`projects/example/` の `AGENTS.md`・`CLAUDE.md`・`settings.md`、`.claude-plugin/marketplace.json`、および skill・hook・output style を1つずつ持つ見本の plugin `plugins/example/` などのひな形が入っている。

## 仕組み

### プロジェクト指示の同期

設定リポジトリの `main` が変わると、次の流れで各プロジェクトの指示が置き換わる。

**プロジェクト指示が入るまでの流れ**

![プロジェクト指示が入るまでの流れ](images/instruction-sync.svg)

`main` の変更は次の毎時の回に、変わったときだけ入る。

毎時の処理のスレッドは Scheduled task で毎時動く Haiku のスレッドである。設定リポジトリでルートからそのプロジェクトのディレクトリまでのパス上にある `AGENTS.md` が前回の反映から変わっていない回は、返事を1行書いて終わるため利用量は小さく済む。

変わっていれば、`projects-core reflect` がパス上の `AGENTS.md` を上から順につなぎ、末尾に `原文:` 行を付けて UTF-8 で 16,000 バイト以下かを確かめる。

プロジェクト指示を書き換えられるのはコーディネーターだけであるため、16,000 バイト以下のときは毎時の処理のスレッドがコーディネーターへ `update_project_settings` での置き換えを依頼する。依頼文はそれだけで手順が分かる書き方になっており、コーディネーター側に特別な指示は要らない。置き換えが終わると、`projects-core` の hook が `原文:` 行の SHA を記録ファイルに残す。

組み立てた全文が UTF-8 で 16,000 バイトを超えたときは置き換えを依頼せず、上限を超えたことをコーディネーターへ知らせる。全プロジェクトの指示の大きさは `projects-core instruction-size` で事前に確かめられる。

### スレッドへの適用

`hooks/instruction-refresh.py` が、スレッドに入っている指示を `main` の今の中身に保つ。設定は無く、初期設定をしていないプロジェクトや claude.ai のプロジェクトを使わない Claude Code でも動く。

- compact の後に、プロジェクト指示の全文と、全文を読んだ plugin の Markdown の今の中身を入れ直す。
- スレッドの途中で、プロジェクト指示の末尾の `原文:` 行の SHA が変わったら今のプロジェクト指示の全文を、同期された plugin の Markdown が新しいバージョンになったら全文を読んだファイルの今の中身を、1回だけ入れる。
- プロセスの再開をはさんだ compact の後に Claude Code の不具合で付け直されない skill について、Skill ツールでの呼び直しを求める。

どの tool の呼び出しも止めず、`additionalContext` で中身を足すだけである。動きの詳細、測定と観測の結果は [スレッドへの適用の hook](docs/instruction-refresh.md) にある。

### 構成要素

plugin `projects-core` は、同期に使う Go のコマンド `projects-core`、スレッドへの適用に使う Python の hook `hooks/instruction-refresh.py`、初期設定や反映の手順をまとめた skill `config-sync` で構成する。

`projects-core` コマンドが持つのは、次の4つのサブコマンドと1つの hook の処理である。

- `init`：対象プロジェクトと設定リポジトリの対応を初期設定・解除する。
- `reflect`：ルートから対象プロジェクトまでのパス上にある `AGENTS.md` を上から順につなぎ、`原文:` 行を付けて UTF-8 で 16,000 バイト以下かを確かめる。
- `instruction-size`：全プロジェクトの指示の大きさを事前に確かめる。
- `instructions-unchanged`：前回入れた SHA からパス上の各段の `AGENTS.md` が変わっていないかを確かめる。毎時の回で変わっていないときに早く終えるために使う。
- 1つの hook の処理：`update_project_settings` の後に `原文:` 行の SHA を記録する hook。

`projects-core` コマンドの本体は公開リポジトリの GitHub Releases から起動時に取得するため、`gh` が無い環境や認証が無い環境でも認証なしの `curl` で取得できる。

## 制約

- プロジェクト指示の上限は UTF-8 で 16,000 バイトである。これは Claude Projects 側の上限であり、超えたときは反映を依頼せずコーディネーターへ知らせる。`AGENTS.md` を変えたら `projects-core instruction-size` で全プロジェクトの大きさを確かめておくとよい。
- 設定の画面や会話で直接変えたプロジェクト指示は、次の反映で設定リポジトリの内容に上書きされる。残したい変更は設定リポジトリに書く。
- ひな形リポジトリ [`u-ichi/projects-core-config-template`](https://github.com/u-ichi/projects-core-config-template) を後から直しても、「Use this template」で作った自分の設定リポジトリには反映されない。

## テスト

```sh
go -C plugins/projects-core/go test ./...
python3 -m unittest discover -s plugins/projects-core/tests
```
