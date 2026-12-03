# projects-core

`projects-core` は Claude Projects のプロジェクト指示を自分の GitHub リポジトリで管理し、レビューして merge した内容だけがすべてのプロジェクトに自動で入り続けるようにする plugin である。

## 解く課題と導入後の構成

Claude Projects を複数使い、プロジェクト指示を自分で書いて保守する利用者を対象とする。導入前の3つの課題（①〜③）と、`projects-core` の導入でそれぞれが解ける箇所を同じ配置で示す。

**導入前の課題と手作業の経路**

![導入前の課題と手作業の経路](images/problem-before.svg)

導入前はプロジェクトごとに設定画面での直接編集かコーディネーターへの依頼を繰り返すしかなく、①履歴とレビューの欠如、②共通部分の写し漏れと食い違い、③書き込むまで気付けない UTF-8 16,000 バイトの上限が課題になる。

**projects-core 導入後の自動反映の流れ**

![projects-core 導入後の自動反映の流れ](images/solution-after.svg)

導入後は自分の GitHub リポジトリ（設定リポジトリ）で PR をレビューして `main` に merge するだけで、`projects-core` が毎時 `AGENTS.md` を結合して上限を確認し、変更があったプロジェクトのコーディネーターへ置き換えを頼む。

設定リポジトリには任意のまとまりの段（`projects/<まとまり>/`）も置け、各プロジェクトの指示は merge 済みの同じ commit の内容にそろう。

## 責務

プロジェクト指示の中身は、すべて各自が自分の GitHub リポジトリ（以下「設定リポジトリ」）に書く。`projects-core` は中身を1行も持たず、各自の設定リポジトリの内容を読み取って組み立て、Claude Projects に入れる仕組みだけを受け持つ。

**plugin と設定リポジトリの受け持ち**

![plugin と設定リポジトリの受け持ち](images/responsibilities.svg)

中身を書くのは各自の設定リポジトリだけで、plugin は読んで組み立てて入れる。

### やること

設定リポジトリの `main` を正として、次の3つを受け持つ。

- ルートから対象プロジェクトのディレクトリまでのパス上にある `AGENTS.md` を上から順につないだ全文を、変わったときだけ各プロジェクトの指示に入れる。途中の段に `AGENTS.md` が無ければ飛ばす。
- つないだ全文が UTF-8 で 16,000 バイトを超えていれば、入れずにコーディネーターへ知らせる。
- どの commit を入れたかを、プロジェクト指示の末尾に付ける `原文:` 行と記録ファイルに残す。

### やらないこと

- 指示の中身（コーディネーターとスレッドの動き方、返信や PR の書き方、カード管理、外部モデルへの委任などの運用ルール）は決めない。各自が自分の設定リポジトリに書く。
- 会話に入っているプロジェクト指示と plugin の Markdown を今の本文に保つこと（compact 後の復元、会話中の更新の差し込み、付け直されなかった skill の呼び直し）は、別の plugin `instruction-refresh` の役目である。

## 推奨運用

ひな形から作った自分の private 設定リポジトリ1つに、各段の指示と設定（`AGENTS.md`・`settings.md`）と、自分の plugin（`.claude-plugin/marketplace.json`・`plugins/<plugin>/`）を並べて管理し、全プロジェクトへ配る運用を勧める。

**設定リポジトリ1つから指示と plugin が届く2つの経路**

![設定リポジトリ1つから指示と plugin が届く2つの経路](images/config-delivery-paths.svg)

設定リポジトリ1つに指示と plugin を並べて置けば、プロジェクト指示は毎時の同期で、skill・hook・output style は marketplace 経由で全プロジェクトのセッションに届く。

**plugin の中身とセッションでの動き**

![plugin の中身とセッションでの動き](images/plugin-contents.svg)

`skills/<名前>/SKILL.md`、`hooks/hooks.json`、`output-styles/<名前>.md`、`tools/` を1つの plugin に並べて置くと、それぞれ異なる仕組みでセッションに効く。

- **plugin の名前の決め方**：`~/.claude/plugins/synced/` の下のフォルダ名は plugin の名前になり、skill や hook は `ls -td ~/.claude/plugins/synced/*/<plugin>*/...` のように名前で自分のフォルダを探す。そのため、名前は有効にしているすべての marketplace の plugin の中で重ならず、ほかの plugin の名前の先頭部分にもならないようにする。`plugin` や `skill` のような種類の語や汎用の語は使わず、何をするかを表す名前にする。
- **plugin のフォルダと世代**：同期された plugin のフォルダは `manifest.json` の `generation` に合わせて `<plugin>`（`generation` が無いか 1）か `<plugin>~g<世代>` になり、前の世代のフォルダが残ることがある。今のフォルダは `manifest.json` の `generation` で決まる（`instruction-refresh` もこの規則で今のフォルダを選ぶ）。

**PR の merge から開いている会話への反映までの流れ**

![PR の merge から開いている会話への反映までの流れ](images/update-delivery.svg)

変更が `main` に merge されると指示と plugin がそれぞれの経路で届き、開いている会話に残る古い本文は `instruction-refresh` が今の本文へ差し替える。

**共通の仕組みと各自の設定リポジトリの境界**

![共通の仕組みと各自の設定リポジトリの境界](images/shared-vs-own-boundary.svg)

公開の plugin とひな形は指示の同期・16,000 バイトの確認・読んだ指示を今の本文に保つ仕組みと CI の確認を受け持ち、各自の設定リポジトリは運用ルールの指示と自分の skill・hook・output style を受け持つ。

## 多段の指示の組み立て

設定リポジトリでは、ルートの `AGENTS.md`、まとまりの段の `projects/<まとまり>/AGENTS.md`、プロジェクトの段の `projects/<まとまり>/<プロジェクト>/AGENTS.md` のように、階層ごとに指示を分けて置く。同期の時に `projects-core reflect` がパス上の `AGENTS.md` を上から順につなぎ、1つのプロジェクト指示へ組み立てる。

**3段の AGENTS.md から1つのプロジェクト指示を作る流れ**

![3段の AGENTS.md から1つのプロジェクト指示を作る流れ](images/hierarchy-assembly.svg)

ルートから対象プロジェクトまでの `AGENTS.md` を上から順につなぎ、末尾に `原文:` 行を付けて1つのプロジェクト指示にする。

`projects-core reflect` は連結した本文の末尾に `原文: <owner>/<repo>@<短い SHA>（AGENTS.md + projects/<まとまり>/AGENTS.md + projects/<まとまり>/<プロジェクト>/AGENTS.md）` の1行（`原文:` 行）を付ける。途中の段に `AGENTS.md` が無ければその段を飛ばしてつなぐ。まとまりの段は任意であり、まとまり無しで `projects/<プロジェクト>/` に直接置いてもよい。

つないだ全文が UTF-8 で 16,000 バイトを超えたときはプロジェクト指示へ入れず、上限を超えたことをコーディネーターへ知らせる。

ファイルの名前と書式、「深い階層ほど個別」という考え方は `AGENTS.md` の標準どおりであり、この plugin が無くても Claude Code や Codex でそのまま読める。一方で、`projects/` の下の1ディレクトリを1つの Claude Project に対応させること、パス上の `AGENTS.md` を上から順に足し合わせて1つのプロジェクト指示にすること、末尾に `原文:` 行を付けること、各段の `settings.md` は `projects-core` 独自の決まりである。

## 仕組み

### プロジェクト指示の同期

設定リポジトリの `main` に PR を merge すると、次の流れで各プロジェクトの指示が更新される。

**プロジェクト指示が入るまでの流れ**

![プロジェクト指示が入るまでの流れ](images/instruction-sync.svg)

merge した内容は次の毎時の回に、変わったときだけ入る。

毎時の処理のスレッドは Scheduled task で毎時動く Haiku のスレッドである。設定リポジトリでルートからそのプロジェクトのディレクトリまでのパス上にある `AGENTS.md` が前回の反映から変わっていない回は、返事を1行書いて終わるため利用量は小さく済む。

変わっていれば、`projects-core reflect` がパス上の `AGENTS.md` を上から順につなぎ、末尾に `原文: <owner>/<repo>@<短い SHA>（AGENTS.md + projects/<まとまり>/AGENTS.md + projects/<まとまり>/<プロジェクト>/AGENTS.md）` の1行（`原文:` 行）を付けて UTF-8 で 16,000 バイト以下かを確かめる。

プロジェクト指示を書き換えられるのはコーディネーターだけであるため、16,000 バイト以下のときは毎時の処理のスレッドがコーディネーターへ `update_project_settings` での置き換えを依頼する。依頼文はそれだけで手順が分かる書き方になっており、コーディネーター側に特別な指示は要らない。置き換えが終わると、`projects-core` の hook が `原文:` 行の SHA を記録ファイルに残す。

組み立てた全文が UTF-8 で 16,000 バイトを超えたときは置き換えを依頼せず、上限を超えたことをコーディネーターへ知らせる。全プロジェクトの指示の大きさは `projects-core instruction-size` で事前に確かめられる。

### 構成要素

plugin `projects-core` は同期に使う Go のコマンド `projects-core`、1つの hook、初期設定や反映の手順をまとめた skill `config-sync` だけで構成する。

`projects-core` コマンドが持つのは、次の4つのサブコマンドと1つの hook の処理だけである。

- `init`：対象プロジェクトと設定リポジトリの対応を初期設定・解除する。
- `reflect`：ルートから対象プロジェクトまでのパス上にある `AGENTS.md` を上から順につなぎ、`原文:` 行を付けて UTF-8 で 16,000 バイト以下かを確かめる。
- `instruction-size`：全プロジェクトの指示の大きさを事前に確かめる。
- `instructions-unchanged`：前回入れた SHA からパス上の各段の `AGENTS.md` が変わっていないかを確かめる。毎時の回で変わっていないときに早く終えるために使う。
- 1つの hook の処理：`update_project_settings` の後に `原文:` 行の SHA を記録する hook。

`projects-core` コマンドの本体は公開リポジトリの GitHub Releases から起動時に取得するため、`gh` が無い環境や認証が無い環境でも認証なしの `curl` で取得できる。

## 入れ方

### 必要な環境

- Claude Projects が使える Claude のアカウント（個人プランでも使える）
- クラウドの環境（Default でよい）
- GitHub

### 手順

1.  公開のひな形リポジトリ [`u-ichi/projects-core-config-template`](https://github.com/u-ichi/projects-core-config-template)（GitHub の template repository）を開き、「Use this template」から自分の private リポジトリを作る。public リポジトリの fork は private にできないため、fork では作らない。
2.  Claude の設定（<a href="https://claude.ai/customize/plugins" target="_blank" rel="noopener noreferrer">https://claude.ai/customize/plugins</a>）で marketplace `u-ichi/agent-plugins` を足し、`projects-core` とあわせて `instruction-refresh`（会話に入っているプロジェクト指示と plugin の Markdown を今の本文に保つ plugin）を入れることを勧める。
3.  同じ <a href="https://claude.ai/customize/plugins" target="_blank" rel="noopener noreferrer">https://claude.ai/customize/plugins</a> で、手順 1 で作った自分の設定リポジトリを marketplace として足し、自分の plugin を入れる。
4.  Claude Project の Repositories に、手順 1 で作った自分の設定リポジトリを入れる。対象のリポジトリには Claude GitHub App が入っている必要がある。
5.  project chat で「skill『config-sync』の『新しいプロジェクトに入れる』に従って初期設定して」と頼む。初期設定ではプロジェクトのディレクトリ（例：`projects/acme/web`）と Claude Project の対応が決まり、設定リポジトリ名が記録され、最初の反映と毎時の定期実行が作られる。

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

## 制約

- プロジェクト指示の上限は UTF-8 で 16,000 バイトである。これは Claude Projects 側の上限であり、超えたときは反映を依頼せずコーディネーターへ知らせる。PR を出す前に `projects-core instruction-size` で全プロジェクトの大きさを確かめておくとよい。
- 設定の画面や会話で直接変えたプロジェクト指示は、次の反映で設定リポジトリの内容に上書きされる。残したい変更は設定リポジトリに PR で入れる。
- ひな形リポジトリ [`u-ichi/projects-core-config-template`](https://github.com/u-ichi/projects-core-config-template) を後から直しても、「Use this template」で作った自分の設定リポジトリには反映されない。

