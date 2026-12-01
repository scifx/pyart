# 待修复文档（pending fixes）

按用户 2026-11-30 的 directive：**先把坑记录在这里，整体优雅化之后再回头修**。
每修一项，把它挪到「已修复」并说明验证方式。本文件是"怕 agent 忘了"
的权威清单，不需要记忆。

状态标记：[P0] 核心机制 / [P1] 明显错误 / [P2] 一致性·文档

## 待修复清单

### ENV（环境值）— 已修复并移交至「已修复」（2026-12-01）

### `info.get` / 反射 [P2]

1. **`info.get 'read'` 的输出**已按"功能有的才暴露"实现（只显示
   `.json .lines .csv .delimiter .withHeaders .html .xml .markdown .toml
   .binary .file .async`）；每个被隐藏的 attr（`.stream .iterator .buffer
   .seek .bytecode`）都以源码注释列在 `files.py` 的 `read` 定义处。
   **恢复方式**：实现对应 attr 后，把它加回 `files.py` 那处 `attrs={...}`
   声明，并删掉注释里的那一项。按 2026-11-30 directive 采用严格暴露
   （未声明即不存在）。
2. 所有 2026-11-30 迁移时被隐藏的 attr（按源码注释搜索 `hidden, not
   implemented`）都是同一待修复机制：
   - **before/after**：`.nanoseconds .milliseconds`（`_shift` 不处理）
   - **iterator 家族**：`.iterator .parallel`（并发未实现）；`maximum`/`minimum`
     的 `.with .value`；`arrange` 的 `.with .descending`；`collect` 的 `.with`；
     `filter` 的 `.first .last`；
   - **io.color**：`.dim .italic .strikethrough .bg`（被接受但无 ANSI 输出，
     有意无操作 —— 若决定补齐样式，一起恢复）
   - **import**：`.lean .version .noparse .gui .noalias .global`（实现完全不读）
   - **to**：`.intrepid .hsl .hsv`；**match?**：`.in`；**split 之外的** `sort`：`.as`；
     **sorted?**：`.descending`；**reverse**：`.exact`；**get/set**：`.field`；
     **shl**：`.safe`；**try**：`.verbose`；**sqrt**：`.integer`；
     **product**：`.cartesian`；**statistics** 家族（variance/deviation/
     skewness/kurtosis）的 `.sample`；**function?**：`.builtin`；
     **permutate**：`.by .repeated .count`（注意：实现读的是未文档化的
     `.size .exact .combinations`，文档本身也要回头核对）；
     **chop**：`.times`；**min/max**：`.index`；**parse**：`.data`；
     **ensure**：`.that`；**panic**：`.code .unstyled`；**call**：`.external .expect`；
     **encode**：`.from .to`；**alphabet**：`.lower .upper .all`；
     **indent/outdent**：`.with`；**request**：`.stream .events .lines .buffer`；
     **execute**：`.buffer`；**write**：`.binary .buffer .seek .async`；
     **delete/copy/move**：`.directory`；`**escape/unescape matches` 以外均已核对）
3. stubs（未实现的 109 个词）现在 `info.get` 显示 `attrs:[]` —— 这是严格
   诚实规则的自然结果；实现这些词时，把对应 attr 写进 inline `@pymeta(attrs=...)`。

### Marshal / 转换层 [P2]

1. `Optional[...]` → Python `None` → `:null` 路径**没有 in-tree 覆盖**；
   改动无回归保护。
2. `Union[a, b]` 入参提示退化为"取第一个非 Optional 成员"；没有做真正的
   有效性校验。
3. `to_value` 无法构造 `:environment` / `:object`；`bytes` → `:binary` ✓；
   `Char/Word/Label` 回 Python 后统一为 `str`，方向不可逆。
4. `list[T]` 提示对 `:range` 的膨胀已修（2026-11-30，`V.Integer` 物化），
   其他可迭代提示（tuple/set）不支持。
5. pymeta 的非空 `param_types` 与（已删除的）docs JSON 描述曾可能漂移 ——
   inline 化之后 inline 元数据就是唯一事实源。

### 反射 [P2]

1. `_resolve_hints` 的逐参数回退（`eval` in module ns）只有隐式覆盖
   （`ev: "Evaluator"` 的 pyword 们），没有专门的单测。
2. 用户在代码里定义的 `function`（如 `f: function [x y]...`）的 reflection
   已和 reference **逐字节一致**（`userdoc.art` 探针），这部分**不要动**。
3. `address:` 字段是 Python `id()`，跨进程无意义，仅格式对齐。
4. `method.distinct` 被隐藏；实现后再恢复。

### Agent-shell 一致性 [P1]

1. `agent.art` `ai.art` `openai.art` `ais.art` `lib/rss.art` `_proj_test.art`
   在 ref 与 port 上 rc 均为 1 —— **exit-code parity only**，这些文件运行时
   依赖网络/AI，无法声称 output parity。
2. `customTools.art` ref/port 均 1；`_proj_test.art` 均 1 —— 同类。

### 分叉的安全网 [P2]

1. `benchmarks/examples/rosetta/json.art`：port 现在与 reference 一致地
   rc=1（`write.json ø object` 双方都 Type Error）——这**不是**例子"修好了"，
   是忠实复现了上游的拒绝行为；不要在 benchmark 里期待 rc=0。
2. `print write.json X ø` 现在返回字符串（不再是 null）；`print write .json`
   不变。
3. `write .json OBJECT FILE` / `write.json VALUE OBJECT`：port 现在与
   upstream 一样抛 Type Error（file 必须 `:null | :string`）——修复了
   "把对象名当文件名写入 CWD"的真实 bug（`.git status` 前曾观察到
   `pyart_convert.txt`、`[name:john ...]`、`[b:2]` 三个 stray）。

### 性能 [P2]

1. 解释器 ~1.5–2 µs/loop iteration，重例子 20–50 s，60 s 超时骑线。
2. 编译缓存/帧优化待整体优雅化后评估。

### 待用户确认（非 bug，但不擅自定）

1. `info.get 'read` 的严格暴露输出（现行为；确认接受或提出调整项）。
2. ~~inline 化后 docs JSON（`builtin_docs.json`）仅服务 stubs + line/source
   元数据~~：已按指示**整体删除**（2026-12-01）—— JSON 及全部遗留
   （`tools/build_builtin_metadata.py`、REPL/反射/测试中的引用）已清除；
   描述/示例全部内联到每个词自己的 `@pymeta`；stubs 的 `info.get`
   只报告"未实现"，不伪造上游契约；`module:` 改为由实现该词的
   `arturo.builtins.<子模块>` 推导；`line:`/`source:` 字段已移除
   （上游该两字段本身是占位符 172）。
3. ~~`signatures.py` 的 `ATTRS` 表~~：已删除（2026-11-30）—— stubs 不再
   暴露上游 attr（严格诚实），`SIGNATURES` 仅供 `audit_upstream_library.py`
   与 `_signature_args` 的末级兜底使用；`SIGNATURES` 的去留本身仍可讨论。

## 已修复（本轮记录，供追溯）

- 2026-12-01 ENV（`:environment` / `env`）端到端修复，并对参考二进制对拍：
  - **此前记录"没有上游参照物"是错的** —— 上游 arturo 确有 `env`
    （`:environment` 类型）。探针确认上游语义：缺失 key → `:null`；
    `env\X: v` 写穿到进程环境（子进程可见）；`env\X: null` 删除变量；
    `new env` → **分离的** `:environment` 快照（不跟随后续写入）；
    `extend env …` → Type Error（位置 1 参数类型必须是 `:dictionary`）；
    `hasKey?` 词上游不存在（端口扩展）；上游 `extend 'env …` 探针卡死
    （端口以 Type Error 确定性拒绝，不静默写穿 os.environ）。
  - 端口实现（`arturo/values.py` `_EnvironView`）：`os.environ` 的活视图，
    读即取 String 物化；`Environment()` = 活视图；`Environment(mapping)` =
    快照（`new env` 用，`copy_value` 特判）；`get_value` 缺失 key →
    `V.Null()`；`set_value` 写穿 / `null`·`nothing` 删除 / 其余 `to_string`
    序列化；`keys`/`values`/`size`/`empty?`/`one?`/`remove.key`/
    `hasKey?`/`key?`/`inspect`/`seq_of`/相等性/打印 全部接入 environment。
  - **plain dictionary 的缺失 key 仍抛 Key Error**（上游同样抛错，保留）。
  - 验证：`/tmp/env_probe.art`、`/tmp/env_full.art`、`/tmp/env_full2.art`
    双端输出对比（除端口独有扩展行外逐字节一致）；门禁全绿
    （test_language 105/105 · doc_examples rc=0 · benchmarks 338/338 ·
    sweep 554/0/85）。
  - 遗留：pyart 扩展词（`distinct`/`total`/`clip` 等）对 environment 的
    迭代语义未定义（按 dictionary 处理，无上游 oracle）；
    `remove.key 'env 'X` 为端口宽容（上游未验证）；`keys` 数量受启动器
    影响（端口进程可见 `LC_CTYPE` → size 18，上游 17）。

- 2026-11-30 Marshal：range→list `AttributeError`（`V.Integer` 物化）
- 2026-11-30 Marshal：裸 `None` → `void`（修复 `print newline`）
- 2026-11-30 `key?` dangling `_has_key` → `NameError`（`_has_key_values`）
- 2026-11-30 `_signature_args` 忽略 pymeta/pyword `param_types` 与用户
  function 的 doc args（byte-identical to ref 探针）
- 2026-11-30 pi meta 空 `example` 盖住 docs 示例（gamma/sin 显示为空）
- 2026-11-30 `write`/`write.json` 参数类型校验（上游 `:null | :string`）
- 2026-11-30 冗余 `export` 死注册（core.py，被 modules.py 覆盖，零引用）已删除
- 2026-11-30 反射严格化：未知 attrs 一律不暴露（`_attribute_specs` 删除
  docs superset 回退）；所有被隐藏的 attr 以源码注释保留供日后恢复

### 端口自创 attr（已实现，已暴露，但上游 docs 没有；2026-11-30 复核）

这些属性是 port 的真实实现，但**上游没有同名声明**，语义是 port 自定的。保留
还是收敛到上游语义，需要用户裁决：

1. `permutate`：port 实现 `.size .exact .combinations`（已暴露）；**上游
   `.by .repeated .count` 完全没有实现** —— 这是行为级分叉，不只是反射问题。
   `permutate.count [A B C]` 上游返回 `6`，port 目前会忽略 `.count` 并返回
   全排列列表。建议实现 `.by`（=`.size` 的上游名）、`.repeated`、`.count`。
2. `flatten`：port 实现 `.depth:N`（限制递归层数）；上游只有 `.once`。
3. `digest`：port 循环 honors `.md5 .sha256 .sha512`（上游 docs 只有 `.sha`，
   port 另加 `.sha1` 为同义词）；上游没有算法选择 attr。
4. `ensure`：port 读 `.message`（自定义失败消息）；**上游 `.that` 未实现**
   —— 文档示例 `ensure.that: "..." -> ...` 在 port 上消息不生效。
5. `match?`：port 实现 `.capture`（返回捕获组）；**上游 `.in`（range）未实现**。
6. `split`：port 另有 `.whitespace`（与 `.words` 同义）与 `.regex`；上游用
   `.by: regex` 传正则。
7. `replace`：port 实现 regex 分支的 `.once .first .firstOnly`（非 regex 分支
   忽略）；上游 docs 没有这些 attr。
8. `strip`：port 接受 `.leading .trailing` 作为 `.start .end` 的同义词。
9. `map`/`select`/`filter`：port 共享实现 honors `.forever`（无限循环直到
   `break`）；上游只有 `loop` 有 `.forever`。map.forever 会无限累积结果
   （footgun），是否保留待裁决。
10. `chunk`：port 实现 `.size:N`（固定大小分块）；上游只有 `.with .value`。
11. `function`/`method`：port 的共享工厂 honors `.public`（模块导出过滤，
    modules.py 消费）与 `.pure`（**只写入 `fn.pure`，无任何消费者** —— 已按
    color-dims 惯例隐藏并注释）。`method` 另 honors `.import .export .memoize
    .inline`（共享工厂实现，上游 docs 只对 function 声明）。
12. `indent`/`outdent`：port 的 `.with` 额外接受 `:char`。

### 反射复核备忘（2026-11-30）

- 全仓库 attr 读取（含 helper 传递、循环常量、跨模块 core.py↔types.py、
  `_paths.py::parse_csv_text`）已逐个核对；`function`/`method` 的 `.pure` 是
  唯一被刻意隐藏但 impl 会读取的属性（无消费者），已记注释。
- `to` 的 `.format .unit`、`extract` 的 21 个 attr、`before`/`after` 的
  7 个时间 attr 都真实存在（循环/跨模块实现），保持暴露。
