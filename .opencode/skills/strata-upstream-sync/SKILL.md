---
name: Strata upstream sync
description: Merge or rebase an updated upstream Strata (Niko1221/Strata) onto a fork that carries local commits (accounts/Keys tab, vision errors, alias presets…). Use when the user says "更新 Strata", "跟上上游", "合并上游", "rebase 到最新", or asks how to pull upstream changes into this fork with local patches.
---

# 把上游 Strata 更新并进本地定制分支

这个仓库是别人上游（`upstream` = Niko1221/Strata）的一个 fork，本地叠了自己的几个提交。
上游非常活跃：**两周能有 2000+ 个提交**（2026-11-23 → 2026-12-08 实测 2741 个提交，v0.2.20 一代 → v0.2.29）。
好在本地定制很集中，只有 5 个提交、24 个文件，且几乎都在 `terminal/serve/`。

先跑报告，再动手；改任何东西都在**独立 worktree** 里做；结束时用备份 tag 兜底。

## 1. 报告：本地到底有多少自己的东西

```sh
bash .opencode/skills/strata-upstream-sync/scripts/update-report.sh
```

它打印：本地独有提交、落后多少、这些提交碰了哪些文件、上游在同一批文件上改了多少。
**只看这一步就能判断难度**：

| 观察结果 | 做法 |
| --- | --- |
| 本地提交少（< 10）、碰的文件和上游重叠少 | 直接 rebase，保留原提交 |
| 重叠文件里上游改了几千行（如 `server.py`） | 仍然 rebase，但按下面的"冲突套路"逐个解 |
| 本地提交互相重叠、一串临时提交 | 先压成一个"本地定制"提交再 rebase，只需解一次冲突 |

硬性前置（先做，代价为零）：

```sh
git fetch upstream --tags
git tag -f backup-before-update-$(date +%Y%m%d) main   # 回滚锚点
git status --short                                      # 有改动先提交或 stash
```

## 2. 在 worktree 里 rebase，不动工作目录

```sh
git worktree add /tmp/opencode/strata-update -b update-test main
cd /tmp/opencode/strata-update
git rebase upstream/main
```

`main` 保持原样，失败就 `git worktree remove --force` 重来。

## 3. 冲突套路（按文件类型）

先分类，再决定策略 —— 盲解一定丢东西：

```sh
for f in $(git status --short | awk '/^UU/{print $2}'); do
  printf "%-40s %s 块\n" "$f" "$(grep -c '^<<<<<<<' "$f")"
done
```

- **`locales/*.json`（翻译）**：几乎永远是"上游加了新 key、我们改了同一批 key 的文案"。
  解法是**两边都要**：保留上游新增的 key，保留我们的文案。用脚本按 key 名合并，别手敲：

  ```sh
  # 冲突块里 HEAD=上游、ours=本地；取上游的 keyFrom 行 + 本地三行，按 key 排序
  python3 - <<'EOF'
  import pathlib, re
  BLOCK = re.compile(r"^<<<<<<< HEAD\n(.*?)^=======\n(.*?)^>>>>>>> [^\n]*\n", re.S | re.M)
  for p in pathlib.Path("terminal/serve/web/locales").glob("*.json"):
      t = p.read_text(encoding="utf-8")
      if "<<<<<<<" not in t:
          continue
      def fix(m):
          keep = [l for l in m.group(1).splitlines(keepends=True) if '"toast.keyFrom"' in l]
          out = keep + m.group(2).splitlines(keepends=True)
          out.sort(key=lambda s: s.split('"')[1] if s.count('"') >= 2 else "")
          return "".join(out)
      p.write_text(BLOCK.sub(fix, t), encoding="utf-8")
  EOF
  for f in terminal/serve/web/locales/*.json; do python3 -c "import json;json.load(open('$f'))" || echo "BAD $f"; done
  ```

- **`docs/*.md`**：上游新增章节 + 我们新增章节，同一个位置相邻 → **两边都留**。
  最快是用 Python 删掉三行标记（`<<<<<<<`、`=======`、`>>>>>>>`），保留两侧正文。

- **同一函数的真冲突（`server.py` 的 `_authorized` 是典型）**：不要选一边，要**重构出同时满足两边的版本**。
  这个仓库的实例：上游把 `_authorized` 改成带 `key_id` 的 `matched_key()`（#5004 每密钥限流），
  本地版本用 `key_matches()` + `accounts.check_key()`。合并结果＝上游结构 + 本地 accounts 分支：

  ```python
  if svc.api_key:
      hit = matched_key(given, svc.api_key)
      if hit is not None:
          self.key_id = hit
          return True
  elif svc.accounts is None:
      return True
  if svc.accounts is not None and given:
      owner = svc.accounts.check_key(given)
      if owner is not None:
          self.account = owner
          return True
  ```

  判断标准：**两边的语义都还在**（本地的新功能照旧生效，上游的新机制照旧生效）。

## 4. 三个必须做的自检（这次踩过）

1. **语法/编译**：`git` 的"自动合并"会在冲突块从函数中间开始时留下**重复的 `def` 行**。

   ```sh
   python3 -c "import ast;ast.parse(open('terminal/serve/server.py').read())"
   node --check terminal/serve/web/app.js && node --check terminal/serve/web/keys.js
   ```

2. **别把上游的行吃掉了**：手写"两边都要"很容易漏掉中间那段。
   解完后回看每个冲突点，确认上游新增的变量/注释/启动检查都还在（实例：`par` / `key_slots` / `api_key_limits_of` 那段漏过一次）。

3. **功能存活清点**：用符号 grep，一条不落才算完。

   ```sh
   for s in "accounts as accounts_api" "def vision_encode_error" "def set_alias_presets" \
            "def set_model_descriptions" "self.log_since" "svc.accounts.check_key" "alias_preset_for"; do
     printf "%-32s %s\n" "$s" "$(grep -c "$s" terminal/serve/server.py)"
   done
   ls terminal/serve/accounts.py terminal/serve/web/keys.js
   grep -c '"/account/' terminal/serve/server.py    # 7 条路由都在
   ```

## 5. 跑测试（别一上来跑全仓库）

这个环境**没有 pytest**，别去 `pip install` 进用户的 `.venv`。测试是 `unittest`，两种都用：

```sh
PY=/home/inspur/Strata/.venv/bin/python      # 本机的 venv（有 numpy 等依赖）；换了机器就改成 <repo>/.venv/bin/python

# 快速档（约 30 秒）：先确认没炸
cd terminal && $PY -m unittest serve.test_accounts serve.test_vision_encode_error serve.test_api_keys

# 中档（约 7 分钟）：serve 的 HTTP 全量，466 个用例，改 server.py 必跑
cd terminal && $PY -m unittest serve.test_server
```

确需 pytest（少数 `serve/test_*.py` 用 fixture 会 `SkipTest`）：装到**独立目录**，不碰用户 venv。

```sh
/home/inspur/Strata/.venv/bin/pip install -q --target /tmp/opencode/pylibs pytest
PYTHONPATH=/tmp/opencode/pylibs /home/inspur/Strata/.venv/bin/python -m pytest serve -q
```

上游现在要求合并前跑 `python tools/check`（GitHub Checks 的全套：`terminal/tests`、`terminal/serve`、
`terminal/tools`、host 的 typecheck/test/build、config snapshot、docs、CMake preset）。
**只在真要往上提交 PR 时跑**；纯私有 fork 的自我更新，上面两档够用，但要跟用户说清楚没跑全套。

## 6. 收尾

```sh
cd /home/inspur/Strata
git reset --hard update-test          # 主目录切到结果
git worktree remove /tmp/opencode/strata-update --force
git branch -D update-test
git rev-list --left-right --count main...upstream/main   # 期望：N  0
```

然后：

- 提醒用户**重启正在跑的服务**，否则还是旧代码。
- 回滚锚点：`git reset --hard backup-before-update-YYYYMMDD`。
- `origin` 是这个 fork 自己，通常落后很多；push 必须 `git push -f origin main`（历史被重写）。
  **先问再推。**

## 7. 给用户的回答里要包含

- 这次跨了多少提交/多少版本、冲突几处、分别怎么合的。
- 哪些测试跑了、哪些没跑（说清"没跑"）。
- 回滚命令，以及下次更新的一句话流程：`git fetch upstream && git rebase upstream/main`。
