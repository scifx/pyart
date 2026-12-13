# pyart 扩展设计（v3 · 定案并已落地）

> 日期：2026-12-13 · 基线 `5fba96b`（= `origin/master`）
> 依据：[`foreign` 官方文档](https://arturo-lang.io/latest/documentation/library/native/foreign)、上游 `src/library/Native.nim`、`src/vm/ast.nim:449`、`src/library/Core.nim:1070`、`src/scripts/console.art:229`；`scifx/arturo-blender` `main` 的 `stdlib/zh-Hans.art`；[`scifx/arturo-language-skill`](https://github.com/scifx/arturo-language-skill) 的 `!` / `import` 验证规则（[`arturo-lang/skills`](https://github.com/arturo-lang/skills) 官方技能库作结构对照）
> 状态：**设计定案，代码已实现**（见 §10），全部门禁绿。

---

## 0. 一句话

> `foreign` 把一个 Python 可调用物变成 `:function` **值**；`import` 是唯一的加载词、`.library` 是它的一个属性；`~/.arturo/repl.art` 与 `~/.arturo/repl.py` 是一对启动文件。
> **没有注册 API、没有动词词族、没有插件协议、没有新加载词。**

| 需求 | 用户写法 | 需要认识的新东西 |
| --- | --- | --- |
| ① 轻松用 Python 函数 | `sqrt: foreign "math.sqrt" [x :floating] :floating` → `sqrt 16` | 1 个词 |
| ② 扩展 REPL 预设词 | `~/.arturo/repl.py` 里写纯 Python 函数，启动即成词 | 0 个 |
| ③ 加一个 py / 文件夹热插拔词库 | 丢进 `~/.arturo/lib/`，`import.library '名字!` | 0 个（就是 `import`） |

**`!` 不是补充，是这套设计能成立的关键。** Arturo 的 `!` 是 execute marker（`opExec`）：把余下代码包进 `do` 块在运行时重新编译。Arturo 建 AST 时用的是「所有词 arity 的快照」，而 `import.library` 是运行时才安装词，所以**同一段已编译代码**里的后续语句看不到新词的 arity。加 `!` 之后：

```arturo
import.library 'slug!                 ; ← 这个 ! 让下面两行在 do 块里重新编译
print slug "Hello, World!"            ; hello-world
print slug.sep:"_" "Hello, World!"    ; hello_world
```

不加 `!` 时词其实已装进 library，但 `slug` 会被当成值打印成 `<function:builtin>` —— 这是上游 Arturo 的既有行为（`import "dummy"!` 同理），不是 pyart 的 bug。技能资料把它列为 verified rule：*"Omitting `!` is the classic pit"*。REPL 每条输入是独立 `exec`、启动文件在任何用户代码解析之前加载，这两处天然不需要 `!`。

---

## 1. 已定决定

| # | 决定 | 落地方式 |
| --- | --- | --- |
| 1 | **`foreign` 与上游同名同形，native = Python**；C FFI 以后再说 | 参数块用 Arturo 类型（`:string :floating …`）而非 C 类型（`:f64 :cint`）；将来实现 C 时用属性区分，不新造词。`foreign` 不在 `signatures.py` 的 494 个声明名里，是 pyart 扩展，不进 parity 普查口径 |
| 2 | **`import` 是唯一加载词，`library` 是它的属性**；默认 `import` 导入 Arturo 模块，`import.library` 导入第三方 / Python 库 | 不新增 `import.python`、不拆 loader、不给 CLI 加 `-l`。所有加载都走 `import` 及其属性 |
| 3 | **默认允许任意标准库** | `Interpreter()` 可直接 `foreign "math.sqrt" …` / `import.library "math"!`；宿主侧只保留两个构造参数：`python_libs=[...]`（额外放行第三方模块，如 `bpy`）、`dispatch=run.main`（线程亲和性，Blender 必需）。语言里不出现白名单词 |
| 4 | **新增函数必须有签名 + example，走文档注释符** | 见 §4：`@pymeta` 内联声明（内置词）、Python docstring 里的 `;;`（`.py` 词库）、函数体里的 `;;`（`.art` 词表）—— 三种写法，同一个解析器 |
| 5 | **`~/.arturo/repl.art` 沿用 Arturo 主分支逻辑**；另加 `~/.arturo/repl.py` 在 REPL 启动时导入 Python 预设函数 | 见 §3.4。路径、`__loading` / `try.verbose [do __startup]`、设置只对本会话生效，全部保持上游语义 |
| 6 | **裸名字从 lib 找；文件路径 / 文件夹路径直接导那个 Python 文件或模块** | 见 §3.3 的解析表。这是用户补充的路径语义 |

---

## 2. `foreign` 教了什么

| 原则 | 上游证据 |
| --- | --- |
| 一个词返回 `:function` **值**；`cosine: foreign 'cos [x :f64] :f64` 之后就是普通调用 | `foreign` 声明 `returns = {Function}` |
| 声明即数据：符号 + `[参数 :类型 …]` + `:返回类型`，同时是 arity、类型检查、`info` 的来源 | `foreign symbol params returns` |
| 可选项走属性（`.from:` / `.free:`），不新增词 | `Native.nim:143-246` |
| 库是一等公民：`import.library "sqlite3"` 放进查找表，libc/libm 常驻 | `Core.nim:1088` |
| 反向也一个词：`callback [x :i32] :i32 twice` | `Native.nim:64-100` |
| **编译器配合但不改语法**：`ast.nim:449` 专为 `foreign` 的赋值登记 arity，否则 `cosine 0.5` 无法分组 | `src/vm/ast.nim:449-470` |

两条容易忽略、却决定「简约」的：

- **参数块不是仪式**：Arturo 建树时就要 arity；运行时反射出的元数对已建好的 AST 无效。所以 `[x :floating]` 是让 `sqrt 16` 成立的最小信息。pyart 的 `_update_arities` 按**节点位置**取第 2 个参数（不是「过滤出常量」），因此 `foreign obj\method [x] :ret` 这种符号为路径的写法也能登记 arity。
- **点号路径写字符串**：`'math.sqrt` 是「字面量 `math` + 属性 `.sqrt`」。要么 `foreign "math.sqrt" …`，要么 `import.library "math"!` + `foreign 'sqrt …`。

Arturo 已有的策略不必重造：`import.lean`（返回字典）、`import.only:`、`import.as:`、`import.force`（覆盖）。**冲突检测、命名空间、改名，语言里本来就有。**

---

## 3. 设计

### 3.1 `foreign` —— pyart 的 native 就是 Python

```arturo
; 最简
sqrt: foreign "math.sqrt" [x :floating] :floating
print sqrt 16                                    ; 4.0

; 上游风格：先加载库，再用字面量取符号
import.library "math"!
cosine: foreign 'cos [x :floating] :floating
print cosine 0.5                                 ; 0.8775825618903728

; 就地限定库
join: foreign.from: "os.path" 'join [a :string b :string] :string

; Python 对象与路径访问
Path: foreign "pathlib.Path" [p :string] :python
f: Path "/tmp/report.txt"
print f\name                                     ; report.txt  ← getattr
f\n: 7                                          ; ← setattr

; Python 的关键字参数走 .kwargs:
round: foreign "builtins.round" [x :floating] :floating
print round.kwargs:#[ndigits: 2] 3.14159         ; 3.14
```

得到的是**普通 Arturo 值**：`type sqrt` → `:function`，`info 'sqrt` 有 args/returns/example，`call 'sqrt [9]` → `3.0`，能进块、能传 `map`。`:python` 值可当 `foreign` 的符号回传（对应上游 `foreign api\getVersion [] :string`），也可对 bound method 直接绑定：

```arturo
scale: foreign b\scale [factor :integer] :integer
```

非可调用符号（如 `math.pi`）同样返回 `:function`，用 `call 'pi []` 取值 —— 保持上游「`foreign` 总返回函数」的契约，不额外造一个「取值」模式。

### 3.2 `callback` —— 对称的反向

```arturo
twice: function [x][2 * x]
cb: callback [x :integer] :integer 'twice
apply: foreign "myutils.apply_twice" [f :python xs :block] :block
print apply cb [1 2 3]                           ; 2 4 6

cb2: callback [x :integer] :integer [x * 10]
print apply cb2 [1 2]                            ; 10 20
```

### 3.3 `import` —— 一个词，一个属性，两种目标

**加载什么**

| 写法 | 加载什么 | 结果 |
| --- | --- | --- |
| `import 'foo!` | Arturo 模块：`foo.art` / `foo/`（含 `info.art`） | 绑定该模块定义的词，与今天一致 |
| `import.library 'foo!` | 第三方 / Python 库 | 见下面的解析规则 |
| `import.lean.library 'foo!` | 同上，但不污染命名空间 | 返回一个字典：`d\area 3.0 4.0` |

**`import.library` 的目标解析**（用户补充的语义）

| 目标长什么样 | 去哪找 |
| --- | --- |
| **裸名字** `slug` / `'slug` | 依次找 `~/.arturo/lib/slug.py`、`~/.arturo/lib/slug/__init__.py`，再找 `ARTURO_PATH` 里的同名位置；都没找到才当 Python 模块名（标准库 / `python_libs` 允许的第三方） |
| **文件路径** `examples/lib/slug.py`、`~/my/slug.py`、绝对路径 | 精确加载那一个 `.py` 文件 |
| **文件夹路径** `examples/lib/geom/`、`~/my/pkg` | 当作 Python 包加载该目录的 `__init__.py` |
| **标准库模块名** `"math"` | 放进 `foreign` 查找表，**不**把几十个函数糊进命名空间 |

判定「像路径」：含 `/`、`\`、以 `~` / `.` 开头、以 `.py` 结尾、绝对路径，或本来就 `exists`。

```python
# ~/.arturo/lib/slug.py  —— 纯 Python，不 import arturo、没有装饰器
import re

def slug(text: str, *, sep: str = "-") -> str:
    """convert TEXT to a url-safe slug
    ;; options: [
    ;;     sep: :string « separator to use instead of a dash
    ;; ]
    ;; returns: :string
    ;; example: {
    ;;     print slug "Hello, World!"            ; hello-world
    ;;     ....
    ;;     print slug.sep:"_" "Hello, World!"    ; hello_world
    ;; }
    """
    return re.sub(r"[^a-z0-9]+", sep, text.lower()).strip(sep)
```

```arturo
import.library 'slug!
print slug "Hello, World!"       ; hello-world
print slug.sep:"_" "Hello!"      ; hello
print info.get 'slug             ; description / args / attrs / returns / example
```

一个**文件夹**就是一个包（`~/.arturo/lib/blender/__init__.py` + 若干模块），`import.library 'blender!` 同样生效 —— 这就是需求③的「加一个 py 或者文件夹」。

**词表 = 一份 Arturo 源码**。arturo-blender 现在用 `vocab/*.json` + authoring 脚本 + `core/artwords.py` 桥接 + 代码生成 + 三方对校做的事，在这里是三行 `foreign` 声明：

```arturo
; ~/.arturo/lib/blender.zh-Hans.art
import.library 'arturo_blender.ops!
创建圆柱: foreign 'cylinder [半径 :floating 高 :floating 位置 :block] :python
细分曲面: foreign 'subsurf   [物体 :python 级别 :integer] :python
上色:     foreign 'paint     [物体 :python 颜色 :string] :python
```

```arturo
import 'blender.zh-Hans!         ; 换语言 = 换一份 .art，不改一行 Python
创建圆柱 0.35 3.0 [0 0 1.5] | 细分曲面 2 | 上色 "#C0392B"
```

### 3.4 REPL：一对启动文件，各管各的语言

`~/.arturo/repl.art` **完全沿用上游 master 逻辑**（`console.art:229-290`）：`__startup: join.path @[path\home ".arturo" "repl.art"]`、`if exists? __startup [__loading: true; try.verbose [do __startup]; __loading: false]`、`Repl` 设置只对本会话生效不落盘。pyart 的 `arturo/repl.py:55` `_STARTUP_PATH` 与 `:359` `_load_plugins()` 已是这个语义，**保留不动**。

`~/.arturo/repl.py` 是它的 Python 对偶：REPL 启动时加载，把文件里的公开函数注册成预设词。同样纯 Python、无装饰器、无 pyart import：

```python
# ~/.arturo/repl.py
import os, time

def pwd() -> str:
    """current working directory
    ;; returns: :string
    ;; example: { print pwd }
    """
    return os.getcwd()
```

**加载顺序**（都在第一个提示符之前、在任何 Arturo 代码被解析之前，因此不需要 `!`）：

```
内置词 → repl.py（Python 预设词）→ repl.art（Arturo 预设函数 + Repl 设置）→ 提示符
```

两个文件各自容错：一个坏了只报一行 `Error loading …`，另一个照常加载，不打断会话；`ARTURO_NO_PLUGINS=1` 同时关闭两者，`ARTURO_REPL_PY` 可改 `repl.py` 路径。CLI 跑脚本时不加载这两个文件；嵌入端可显式 `interp.load_startup(path)`。

**命名区分**：仓库里的 `arturo/repl.py` 是 REPL 的实现；`~/.arturo/repl.py` 是用户/库文件。二者互不相关。

---

## 4. 函数签名与 example：统一走 `;;` 文档注释符

arturo-blender 的 `stdlib/zh-Hans.art` 是范本（pyart 已支持，见 `reflection.py:104` `parse_user_doc_comments`）：

```arturo
摆平: function [物体集 :string :dictionary :block][
    ;; description: « 当地板用：不会动，但挡得住别的东西
    ;; options: [
    ;;     形状: :string   « 碰撞形状，默认「网格」
    ;;     摩擦: :floating « 摩擦系数
    ;; ]
    ;; returns: :dictionary :block
    ;; example: {
    ;;     摆平 "地面"
    ;;     找物体 "台子*" | 摆平 .摩擦: 0.9
    ;; }
    默认 '形状 "网格"
    默认 '摩擦 null
    设刚体.被动 .形状: 形状 .摩擦: 摩擦 物体集
]
```

四种来源，一个 `info` 出口：

| 词来自哪 | 签名 | 文档 / example |
| --- | --- | --- |
| **pyart 新增内置词** `foreign` / `callback` | `@pymeta(args={…}, returns=…, attrs={…})` 内联声明（pyart 把元数据从外部 JSON 移到定义处，等价物就是 `;;`） | `@pymeta(example=[…])`，见 `arturo/builtins/native.py` |
| **`.py` 词库函数** | `inspect.signature` → 位置参数 / `.属性` / 类型（复用 `py.build_spec`） | docstring 里的 `;;` 行 → `parse_user_doc_comments` → `V.Function.doc` |
| **`.art` 词表 / 成品词** | `function [x :string][…]` 参数表 | 函数体里的 `;;`（**今天已可用**，无需改动） |
| **`foreign` 生成的词** | `foreign` 的参数块（含本地化参数名） | 被绑定 Python 对象的 `;;` docstring；没有则自动生成一个可跑的 `f: foreign …` 示例 |

`foreign` / `callback` / `import` 三处 `@pymeta` 都带 `args` / `returns` / `attrs` / `example`；`import` 的 `attrs` 明确声明 `.library .lean .only .as .force`，并全部在 `_import` 里 `attr(...)` 消费（`tools/attrs_audit.py` 保持 clean）。

**门禁**：`tools/extension_docs.py` 检查新增内置词的 `info.get`、示例 `.py` / `.art` 里每个公开函数的 `;; returns` / `;; example`，并**逐条执行**这些 example；缺文档或 example 跑不通直接判红。

---

## 5. 冲突 / 命名空间 / 元数据：全部复用已有机制

| 需求 | 用现成的 | 实现 |
| --- | --- | --- |
| 只拿字典、不污染命名空间 | `d: import.lean.library 'foo!` | `.lean` 返回 `V.Dictionary` |
| 只取几个词 | `import.only:['double] .library 'slug!` | `.only:` 过滤 |
| 改名 / 多语言映射 | `import.as:#[slug: 'toSlug] .library 'slug!` | `.as:` 映射 |
| 允许覆盖 | `import.force.library 'slug!` | `.force` 同时覆盖 `ctx.syms` 里的活符号 |
| 函数文档 | `;;` 数据注释 → `info '词` | `reflection.py:104` + `native.arturo_doc` |
| REPL 可见性 | `help` / `lookup` / TAB 读活的 `library` | `_iter_builtins()` 改为遍历 `library.items()`，排除 stub |

**没有 `WordSpec`、没有 `WordConflict`、没有 `Library.extensions`、没有 entry points、没有编译期预扫描。** 曾经考虑过「静态解析 Python 文件签名来预登记 arity」，在读到 `arturo-language-skill` 的 `!` 规则后删掉了 —— 语言里本来就有正确答案，不该再发明一层。

---

## 6. 安全、线程与 Blender

- **任意标准库默认放行**；第三方模块（含 `bpy`）必须 `Interpreter(python_libs=["bpy"])`，否则给出明确错误 `pass Interpreter(python_libs=['bpy'])`。路径加载的用户文件当然放行。
- 宿主可传 `dispatch(fn, args, kwargs) -> result`，所有 Python 调用经它转发。arturo-blender 的 worker 线程 → 主线程 `bpy` 队列就是这一种；语言里没有「白名单词」「线程词」。
- `callback` 捕获创建它的 evaluator，同步调用 Arturo 函数；跨线程回调的序列化由宿主负责（与 arturo-blender 现状一致）。
- Python 异常统一映射为 `ArturoError`（Type / Value / Key / Index / Python Error …），不会漏出裸 traceback。
- `:python` 值持有活引用，`f\name` / `f\name:` 直接 getattr/setattr；`.free` 属性按上游接受但为 no-op（生命周期归 Python GC）。

---

## 7. 已落地代码

| 文件 | 改动 |
| --- | --- |
| `arturo/native.py`（新） | `NativeState`（模块加载表 / `python_libs` / `dispatch`）、`PythonObject` 转换、`;;` docstring 解析、`foreign` / `callback` / `import.library` / `repl.py` 启动加载 |
| `arturo/builtins/native.py`（新） | `foreign`（arity 3、`.from:`、`.free`）、`callback`（arity 3），均带 `@pymeta` 签名 + 可跑 example |
| `arturo/values.py` | `PythonObject`（`kind="python"`）、`TYPES`、`to_string`、`same_value` |
| `arturo/ast.py` `_update_arities` | 移植 `ast.nim:449`：`store` 的子调用是 `foreign` 时按第 2 个位置参数登记 `user_arities[name]` |
| `arturo/builtins/collections.py` | `get_value` / `set_value` 的 `kind == "python"` 分支 |
| `arturo/builtins/core.py` `_import` | `.library` / `.lean` / `.only:` / `.as:` / `.force`；`@pymeta` 声明与 example 更新 |
| `arturo/builtins/__init__.py` | `install()` 加载 `native` 模块 |
| `arturo/__init__.py` | `Interpreter(python_libs=…, dispatch=…)`、`interp.load_startup(path)` |
| `arturo/repl.py` | `~/.arturo/repl.py` 启动加载（在 `repl.art` 之前）、`help`/`lookup`/TAB 读活符号表 |
| `examples/lib/`、`examples/repl.py`、`examples/repl.art` | 单文件词库、文件夹包、本地化 `.art` 词表、两份启动文件示例，全部带 `;;` |
| `tests/test_foreign.py`、`test_libraries.py`、`test_repl_startup.py` | 33 个新检查 |
| `tools/extension_docs.py` | 签名/example 门禁 |

**不碰**：`signatures.py` 的 494 个声明名、`ast.py` 的语言语义、任何上游 builtin 行为、stdlib-only 约束。

---

## 8. 门禁结果（2026-12-13）

```
163/163 language checks passed           tests/test_language.py
 16/16  native FFI checks passed         tests/test_foreign.py
 11/11  library checks passed            tests/test_libraries.py
  6/6   REPL startup checks passed       tests/test_repl_startup.py
 18/18  extension documentation checks  tools/extension_docs.py
156 declared attributes — clean          tools/attrs_audit.py
  7/7   new builtin examples ran         tools/examples_check.py (filtered)
python3 -m compileall -q arturo tests tools   ok
```

`tools/examples_check.py` 全量 738/870 通过，其余失败均为基线里已记录的上游文档示例（未实现的 builtin、`dummy` 包、`somefile.art` 等）；新增的 `foreign` / `callback` / `import.library` 示例全部干净。

---

## 9. 分期回顾

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| 一 | `:python` 值 + 4 个钩子；`foreign`（签名/example）；`_update_arities` 移植 | ✅ |
| 二 | `callback`（签名/example） | ✅ |
| 三 | `import` 的 `.library .lean .only .as .force`；裸名字 / 文件路径 / 文件夹；`;;` docstring → `info` | ✅ |
| 四 | `~/.arturo/repl.py` 启动加载；`help`/`lookup`/TAB 活符号表；文档与 `examples/lib/` | ✅ |

**下一步建议**：C FFI 作为后续独立议题。arturo-blender 只做离线兼容性对照（见 §11），不作为主要测试载体；包装验证优先用 numpy / statistics / tk 这类常用库。

---

## 10. 已知语言约定（不要当 bug 修）

1. `'math.sqrt` = 字面量 + 属性；点号路径写字符串，或 `import.library` + 裸字面量。
2. `import` / `import.library` 之后，同一段已编译代码里的新词需要 `!`（或 `do ::`）重新编译。启动文件与 REPL 单条输入不受影响。
3. 零位置参数 + `.属性`：属性只能挂在最后一个位置参数之前（上游语义，arturo-blender 已核实）。
4. `callback` 传函数值用 `'名字` 或内联块（裸写绑定了函数的词 = 调用它）。
5. `foreign` 对非可调用符号也返回 `:function`；取值用 `call 'pi []`。

---

## 11. 追加复核（同日五点）

| # | 用户问题 | 结论 | 落地 |
| --- | --- | --- | --- |
| 1 | 标准函数库能否像 site-packages 一样引入 `.art` 外部库 | ✅ 同一目录同时容纳 `.art` / `.py`；裸名找 `<name>.art`、`<name>/info.art`、`<name>.py`、`<name>/__init__.py`；显式路径优先；`ARTURO_PATH` 多入口；`import.lean` 提升/移除新符号 | `core._import` 的 `_art_candidates` / `_eval_art_source`；`native.library_dirs()`；`tests/test_art_libraries.py` 8/8 |
| 2 | `foreign` 是否强到可完全重写标准库 | ⚠️ 值进值出的绝大多数词没问题（审计 13/13）；控制流 / 惰性 / 栈与作用域 / 自定义语法**不行**，参数已求值、拿不到 `ev`。**按要求未重写 stdlib** | `tests/test_foreign_capability.py`；`docs/FOREIGN_CAPABILITY.md` |
| 3 | 是否破坏 arturo-blender 兼容性 | ❌ 无回归：新 pyart 与 `HEAD` 基线结果逐项相同 | 离线 fake-`bpy`：`run_offline` 36/2、`run_embedded` 56/3、`check_vocab` 问题 0/提示 2、`check_vocab_docs` PASS 123/123；差异为 master 与 vendor 快照的既有差异 |
| 4 | 不用 Blender 做主测试，改包常用 Python 库 | ✅ numpy 2.4.6（venv 真跑）、statistics（标准库）、tkinter（无 `_tkinter`，用 stand-in 验证词表） | `examples/wrappers/`、`tests/test_wrappers.py` 5/5 |
| 5 | 原函数包装是否足够优雅 / 新方案 | ⚠️ `@pyword` 单函数优雅，体系有三套语义不一致的入口；已统一 `;;` 解析与未知对象返回；**提出并原型实现「一行词表」** | `docs/WRAPPING_REVIEW.md`；`import.only:… .as:… .library "numpy"!`；`tests/test_libraries.py` 13/13、`tests/test_pyword_parity.py` 3/3 |

本轮顺带修掉三个实测缺口：`numpy.int64`/`float64` 按声明类型收窄（`:any` 走 `numbers.Number` 归一）；`marshal.coerce_return` 不再把未知对象 `str()` 成字符串而是 `:python` 活引用；`@pyword` 的 `;;` 注释改走统一解析器。第三方模块新增 `ARTURO_PYTHON_LIBS` 环境变量（等价于 `Interpreter(python_libs=[…])`），方便 CLI/REPL 直接跑 numpy 词表。

**新增文档**：[`FOREIGN_CAPABILITY.md`](FOREIGN_CAPABILITY.md)（能力边界与线程/安全）、[`WRAPPING_REVIEW.md`](WRAPPING_REVIEW.md)（优雅性复核与新方案）。

**全部门禁（本轮末）**：`test_language` 163/163、`test_foreign` 16/16、`test_foreign_capability` 13/13、`test_libraries` 13/13、`test_art_libraries` 8/8、`test_wrappers` 5/5、`test_pyword_parity` 3/3、`test_repl_startup` 6/6、`tools/extension_docs.py` 18/18、`tools/attrs_audit.py` 156 属性 clean、`compileall` 通过；arturo-blender 离线对照新旧一致。

---

## 附：依据

| 结论 | 出处 |
| --- | --- |
| `foreign` 签名 / `.from:` / `.free:` / 示例 | [官方文档](https://arturo-lang.io/latest/documentation/library/native/foreign)、`src/library/Native.nim:143-246` |
| `foreign` 给绑定变量登记 arity | `src/vm/ast.nim:449-470` |
| `import.library` 与 `.lean .only .as .force` | `src/library/Core.nim:1070-1160` |
| `callback` 签名与示例 | `src/library/Native.nim:64-100` |
| `repl.art` 启动逻辑 | `src/scripts/console.art:229-290`；pyart `arturo/repl.py` |
| `!` 是 execute marker，`import "pkg"!` 为标准写法 | `scifx/arturo-language-skill` `references/practical-rules.md`「Importing local files: the `./{file}!` pattern」、`SKILL.md:325`；pyart `arturo/ast.py:717`（`!` 编译为 `do` 节点） |
| `;;` 数据注释解析 | `arturo/reflection.py:104` `parse_user_doc_comments`、`:170` `_parse_options`、`:200` `_split_examples`；arturo-blender `stdlib/zh-Hans.art` |
| pyart 侧现状 | `arturo/py.py`（`build_spec`）、`arturo/marshal.py`、`arturo/ast.py:286`、`arturo/builtins/core.py:1352`、`arturo/signatures.py:204` |
| arturo-blender 词表现状 | `core/artwords.py`、`core/registry.py`、`vocab/*.json`、`tools/check_vocab_docs.py`、`vendor/PROVENANCE.md` |
