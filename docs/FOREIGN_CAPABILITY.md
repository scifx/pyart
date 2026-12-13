# `foreign` 能力审计：能否「完全重写标准库」？

> 2026-12-13 · 只验证，**不重写标准库**（按用户要求）
> 可执行审计：`python3 tests/test_foreign_capability.py` → `13/13`
> 相关：`docs/EXTENSION_PLAN.md` v3、`docs/WRAPPING_REVIEW.md`

---

## 0. 结论（先说答案）

**「`foreign` 足够强大」这句话，对绝大多数标准库词成立；对「完全重写整个标准库」不成立。**

| 范围 | 判定 | 证据 |
| --- | --- | --- |
| 纯函数 / 计算 / 转换 / I-O / 容器 / 数学 / 序列化 | ✅ 没问题 | 13 项审计全绿，含 numpy、statistics、json、tk 词表实测 |
| Python 类、实例、绑定方法、属性、下标协议、迭代器、生成器 | ✅ 没问题 | `:python` 活引用 + `get_value`/`set_value` 的 `getattr`/`__getitem__` 回退 |
| kwargs、可选参数、常量、多态返回、`None`、异常、类型检查 | ✅ 没问题 | `.kwargs:`、`foreign "math.pi" [] :floating`、`:any`、异常→`ArturoError` |
| Arturo → Python 高阶调用 | ✅ 没问题 | `callback` + `map`/`call_block` 实测 |
| **控制流 / 惰性求值 / 栈与作用域 / 自定义语法** | ❌ **做不到** | 参数在 Python 看到之前已求值；`:block` 变成惰性数据 `list`，不是可执行的 block；`foreign` 拿不到 `ev` |
| **宿主线程亲和 / 安全边界** | ⚠️ 部分 | `Interpreter(dispatch=…)` 能把调用切回主线程，但这是宿主策略，不是语言词；`foreign` 本身无 evaluator 访问权，这是**优点**（沙箱边界） |

所以：**用 `foreign` + `callback` + `import.library` 可以重写标准库里「值进值出」的绝大部分词，且不改写任何 stdlib 代码就能验证这一点**；但 `if`、`while`、`loop`、`function`、`break`/`continue`、栈语义、属性解析、中缀/infix 注册、`:bytecode` 循环计划这类词，必须仍然由带 `ev` 的内置实现（`@builtin` / `impl`，或 `@pyword` 的 `ev:` 透传）承担。

---

## 1. 审计方法

`tests/test_foreign_capability.py` 直接绑定真实 Python 可调用物（`math`、`json`、`builtins`、一个临时 probe 模块），每一项都断言 **Arturo 侧输出** 与 **Python 侧实际收到的值**。不是列 API，是量边界。

| # | 能力 | Arturo 片段 | 结果 |
| --- | --- | --- | --- |
| 1 | 一元 / 多元函数 | `sqrt: foreign "math.sqrt" [x :floating] :floating` | `4.0`、`34` |
| 2 | 可选参数 / kwargs | `round.kwargs:#[ndigits: 2] 3.14159` | `3.14` |
| 3 | 模块常量（零元） | `pi: foreign "math.pi" [] :floating` + `call 'pi []` | `3.1415926…` |
| 4 | 多态返回 | `json.loads` → `:dictionary` / `:integer` | `:any` 正常往返 |
| 5 | `None` → `null` | `f: foreign …nothing [] :any` | `null` |
| 6 | 类 / 绑定方法 / 属性 | `Box 5` → `b\n: 9` → `foreign b\scale` | `5` / `27` |
| 7 | 序列 / 映射下标 | `xs\0: 99`、`d\name: "Ada"` | 双向生效 |
| 8 | 迭代器保持活对象 | `iter [1 2 3]` → 两次 `next` | `1`、`2` |
| 9 | 高阶 + Arturo 回调 | `cb: callback [x :integer] :integer [x * 10]` → `builtins.map` | `10 20 30` |
| 10 | Python 异常 | `ValueError("boom")` | `ArturoError / Python Error` |
| 11 | 声明类型检查 | `sqrt "x"` | `Type Error` |
| 12 | 参数求值边界 | `print record mark`（`mark` 打印 `evaluated`） | Python 收到 `42`，**不是** AST / block |
| 13 | 沙箱边界 | `fn.body is None`、`fn.impl is not None` | `foreign` 无法接触 evaluator 栈 |

补做（`tests/test_wrappers.py`、`examples/wrappers/`）：

* `statistics` 纯标准库词表 → `5.0 / 4.5 / 2.0 / 4`
* `numpy` 2.4.6（临时 venv 真跑）→ `2.5 / 10.0 / 30 / linspace / reshape`
* `tkinter` 词表（沙箱无 `_tkinter`，用同名 stand-in 模块）→ 构造、`title`、`pack`、`mainloop`、`.kwargs:` 全通

---

## 2. 为什么「完全重写」不成立（三条硬边界）

### 2.1 参数是值，不是语法

```
record: foreign "…record" [x :any] :any
mark: function [][print "evaluated" 42]
print record mark
```

输出 `evaluated` 在 `42` 之前；`probe.seen[-1] == 42`（Python `int`）。Arturo 编译器先把参数求值，Python 拿到的是**结果**。`if`/`unless`/`while` 的全部语义是「决定要不要执行这个 block」，所以 `foreign` 不能实现它们。

### 2.2 `:block` 参数是惰性数据，不是可执行块

```
窥: foreign "_cap2.peek" [x :block] :any
窥 [1 + 2 print "hi"]
```

Python 收到 `list: [1, <symbol '+'>, 2, 'print', 'hi']`。`marshal._infer` 把 `V.Block` 递归转成 Python 列表，但没有 `ev`，无法 `do_block`。`foreign` 生成的函数满足 `body is None and impl is not None` —— 它不参与 AST。

**可绕过的部分**：`callback` 能把一个 Arturo block 包成 Python callable，于是 `map`/`filter`/自定义高阶词可以由 Python 驱动执行（`call_block(f, n)` 实测 `0 2 4`）。但 `callback` 固定 arity、固定返回类型，且只能「调用」，不能读取/改写栈、作用域、collector 或 `break` 信号。

### 2.3 其余仍需要 `ev` 的词类

| 词类 | 需要的能力 | 现有落点 |
| --- | --- | --- |
| 控制流 | 条件/重复执行 block | `@impl("if")`、`@impl("while")` |
| 循环与迭代 | `:bytecode` 循环计划、`break`/`continue`、collector | `arturo/builtins/iterators.py` |
| 作用域 | `ev.ctx.set`、frame、撤销日志 | `@impl("unset")` 等 |
| 属性 / 元信息 | 任意 `.attr:` 读取、`info.get` 结构 | `@pymeta` 内置词 |
| 自定义语法 | infix/prefix 注册、arity 快照 | `ast.py` |

`@pyword` 一直保留 `ev: "Evaluator"` 首参透传，所以**pyart 原包装机制**理论上可以写这些词；但那是 Python 侧注册，不是 `foreign`。这是「`foreign` 不够」与「pyart 整体不够」的区别。

---

## 3. 值往返与类型收窄（本轮补的三个真缺口）

审计 + numpy 实测暴露了三处会导致「看起来能跑、其实失真」的问题，已修并加回归：

1. `numpy.int64` / `numpy.float64` 不是 Python `int`/`float`。声明 `:floating` 时原实现回退成 `:python`，打印 `np.int64(10)`。→ `to_arturo` 按声明类型做 `float`/`int` 收窄；`:any` 时用 `numbers.Integral`/`Real` 归一成 Arturo 数。
2. `marshal.coerce_return` 对未知对象 `V.String(str(result))`，把对象**静默变成字符串**。→ 改为 `V.PythonObject`（`:python` 活引用），与 `foreign` 一致。
3. `@pyword` 把 docstring 里的 `;;` 整段塞进 `example`，`info.get` 出现 `;; returns: :string` 这种脏 example。→ 统一走 `reflection.parse_python_doc_comments`（`tests/test_pyword_parity.py` 3/3）。

---

## 4. 线程与宿主（Blender 语境）

`NativeState.invoke` 是唯一调用出口：

```python
Interpreter(python_libs=["bpy"], dispatch=bpy.app.timers.register)
```

`dispatch(target, args, kwargs)` 由宿主决定在哪个线程调用；`foreign` / `import.library` / `callback` 全都经过它。arturo-blender 的 `embedded.py` 已有主线程派发，pyart 不重复造词、也不在语言层做白名单（用户已定「允许任意标准库」）。第三方根由 `Interpreter(python_libs=[…])` 或 `ARTURO_PYTHON_LIBS=numpy,tkinter` 显式放行。

**结论**：`foreign` 的能力边界同时是它的安全边界 —— 它拿不到 evaluator AST、不能改作用域，只有 `dispatch` 这一处宿主钩子。对 Blender 这种单线程 API 宿主，这比「给 Python 函数全权」更可控。

---

## 5. 复核命令

```bash
python3 tests/test_foreign_capability.py     # 13/13
python3 tests/test_wrappers.py               # 5/5（numpy 在 venv 中 5/5）
python3 tests/test_pyword_parity.py          # 3/3
python3 tests/test_libraries.py              # 13/13
python3 tests/test_art_libraries.py          # 8/8
```
