# 函数包装优雅性复核与新方案

> 2026-12-13 · 在五点复核（`.art` 外部库、`foreign` 能力审计、arturo-blender 兼容性、numpy/tk 包装）**之后**写
> 相关：`docs/EXTENSION_PLAN.md` v3 §11、`docs/FOREIGN_CAPABILITY.md`

---

## 1. 原本的 `@pyword` 够优雅吗？

**结论：单个函数很优雅，作为一套体系不够优雅。** 需要区分两件事：

* `@pyword` 本身：`@pyword def slug(text: str) -> str:` → 立刻成为 Arturo 词，带 arity、`info.get`、属性、类型转换。这是 pyart 早期最漂亮的一笔，比「注册 API + WordSpec + 动词词族」简洁得多。
* 把它当成「pyart 的函数包装」整体：本轮之前存在 **三套并行、语义还不一致** 的绑定机制。

| 机制 | 写在哪 | 签名来源 | 未知返回对象 | `;;` 文档 |
| --- | --- | --- | --- | --- |
| `@pyword` | Python 装饰器 | 类型注解 | `str(obj)` **静默丢失对象** | 当成普通 example 文本 |
| `foreign` | Arturo 代码 | `[x :floating] :floating` 手写 | `:python` 活引用 | 结构化解析 |
| `import.library` | Python 文件 / `import` 属性 | 注解 + `;;` | `:python` 活引用 | 结构化解析 |

三处不优雅的地方，都是实测出来的，不是审美判断：

1. **语义分裂**：同一个 Python 类实例，经 `foreign` 回来是 `:python`，经 `@pyword` 回来是 `:string`；同一份 `;;` 注释，在 `.py` 词库里是签名，在 `@pyword` 里是乱码 example。
2. **签名重复**：包装 numpy 要在 Arturo 里把每个函数的参数类型再写一遍（见 `examples/wrappers/numpy.art` 8 行 `foreign`），Python 侧 `inspect.signature` 明明已经有了。类型一改，两边不同步。
3. **一处概念三个入口**：「把一个 Python callable 变成 Arturo 词」被拆成装饰器、语言词、批量导入；用户要先判断自己在哪一侧。

**本轮已做的收敛（不改变公开 API）**

* `reflection.parse_python_doc_comments` 成为唯一 `;;` 解析器；`native.arturo_doc` 改为薄封装，`@pyword` 也走它 → `info.get` 三种来源同形。
* `marshal.coerce_return` 未知对象改为 `V.PythonObject`；`tests/test_pyword_parity.py` 3/3 断言 `type b` == `:python`、`b\n` == `7`。
* `to_arturo` 补 `numbers.Number` 归一，numpy 标量按 Arturo 数往返。

---

## 2. 新方案：**一行词表（one-declaration vocabulary）**

不是新词、不是新协议、不是新加载器。仍然只有 `import`，只是把已有的 `.only:` / `.as:` 属性从「过滤用户词库」推广到「从 Python 模块选词」：

```arturo
import.only:['array 'linspace 'mean 'sum 'dot 'reshape]
    .as:#[array: '数组 linspace: '等差 mean: '均值
          sum: '求和 dot: '点积 reshape: '改形]
    .library "numpy"!

a: 数组 [1 2 3 4]
print 均值 a                          ; 2.5
xs: 等差.kwargs:#[num: 5] 0.0 1.0
print 转文本 xs                       ; [0. 0.25 0.5 0.75 1.]
```

对比原方案（`examples/wrappers/numpy.art`）：

```arturo
import.library "numpy"!
数组: foreign "numpy.array" [数据 :block] :python
等差: foreign "numpy.linspace" [起 :floating 止 :floating 个数 :integer] :python
均值: foreign "numpy.mean" [数据 :python] :floating
求和: foreign "numpy.sum" [数据 :python] :floating
点积: foreign "numpy.dot" [左 :python 右 :python] :any
改形: foreign "numpy.reshape" [数据 :python 形状 :block] :python
```

**三条设计原则**

1. **Python 是唯一事实来源**：arity、参数类型、返回类型由 `inspect.signature` + 注解推断；`;;` docstring 是唯一元数据；不要求用户在 Arturo 侧复述签名。
2. **语言里只有 `import` 及其属性**：`.only:` 选词、`.as:` 改名、`.force` 覆盖、`.lean` 隔离、`.kwargs:` 传可选参数 —— 全是你已经决定的「所有加载变体都归 `import` 管」。零新增词、零 entry point、零 WordSpec。
3. **生成词仍然是普通 `:function` 值**：有 arity、`param_types`、`info.get` 签名和**可运行 example**（自动生成为同一条 `import.only:…` 声明 + `print 词 1`），`!` 编译屏障照旧。

**为什么与 Arturo 理念一致**：Arturo 用属性修饰词（`sort.as:'…`、`join.with:" "`）、用 block 与 dictionary 做配置、用 `;;` 数据注释做自省、用 `info` 反射；这里没有引入括号调用、没有类、没有装饰器语法、没有新动词，只是给 `import` 的一个属性增加了「选中即绑定」。词表本身就是一段 Arturo 代码，可以 `import`、可以 `import.lean` 成字典、可以放进 `~/.arturo/repl.art`。

### 已落地的原型范围

| 能力 | 实现 |
| --- | --- |
| 从 Python 模块按名选词 | `native.import_library` 中 `wanted = .only:` 或 `.as:` 的 key |
| 签名推断 | `native.infer_foreign_signature`：必选位置参数 → Arturo 参数；默认值 / keyword-only / `*args` 之后的 → `.kwargs:` |
| 类型推断 | `int/float/str/bool/list/tuple/dict/bytes` → Arturo 类型；其余 `:any` |
| 复用 `foreign` 全部语义 | `make_module_word` 构造参数块后调用 `make_foreign`（`.kwargs`、异常、转换、`dispatch`、文档） |
| 改名 / 冲突 | `.as:` 映射；`.force` 覆盖；默认仍检测冲突 |
| 不污染命名空间 | 裸 `import.library "math"!` 仍只加入 `foreign` 查找表（原有测试保持绿） |
| 第三方模块放行 | `Interpreter(python_libs=["numpy"])` 或 `ARTURO_PYTHON_LIBS=numpy` |

`C` 扩展若无 `inspect.signature`，给清晰报错并引导写显式 `foreign "path" [params] :return` —— 不猜 arity。

---

## 3. 取舍与推荐

| 场景 | 推荐 | 原因 |
| --- | --- | --- |
| 包装一个第三方库 / 一批标准库函数 | **一行词表**（`.only:` + `.as:`） | 无重复、自动签名/example、改名天然支持多语言词表 |
| 单个函数、需要精确 Arturo 类型或多类型联合 | `foreign "path" [x :floating] :floating` | 显式类型能收窄 `np.int64 → :floating` 这类返回 |
| 惰性 / 控制流 / 需要 `ev` | `@builtin` + `impl`，或 `@pyword` 的 `ev:` 透传 | `foreign` 参数已求值（见 `docs/FOREIGN_CAPABILITY.md` §2） |
| Python 宿主内嵌、要复用现有 Python 函数 | `@pyword` | 本轮已与 `foreign` 统一对象/文档语义 |
| Arturo 侧词表、本地化词 | `.art` 文件 + `import`（新增的 site-packages 规则） | 同一 `ARTURO_PATH` / `~/.arturo/lib` 目录同时容纳 `.art` 与 `.py` |

**已知限制（不藏）**

* 推断出的返回类型通常是 `:any`（第三方库少有注解），数值子类靠 `numbers.Number` 归一；要精确 `:floating` 仍写显式 `foreign`。
* `.kwargs:` 需要字典字面量；流水线 `|` 与带属性调用连写在当前 pyart 解析器里有已知 arity 分组问题（示例已改用命名中间值规避，属既有语言约定，见 v3 §10）。
* `inspect.signature` 推断只覆盖必选位置参数，Python 侧若大量依赖可选位置参数，需要 `.kwargs:` 或显式声明。
* 这不是重写标准库，也没有删掉 `@pyword`；三套入口仍在，但**未知对象与 `;;` 文档语义已统一**。`@pyword` 的 `None → void`、`Optional → null` 仍按其既有契约保留（`foreign` 的 `None → null` 不变），没有为了「统一」而破坏已有词。新增的是「库级包装」的最简形式。

---

## 4. 证据

```bash
python3 tests/test_wrappers.py                     # 5/5（含 numpy/tk/statistics）
PYTHONPATH=. ARTURO_PYTHON_LIBS=numpy \
  /tmp/pyart-venv/bin/python tests/test_wrappers.py   # 5/5，numpy 2.4.6 真跑
python3 tests/test_libraries.py                    # 13/13（含 .only/.as 新形式）
python3 tests/test_pyword_parity.py               # 3/3
python3 tests/test_foreign_capability.py          # 13/13
python3 -m arturo examples/wrappers/demo-statistics.art
ARTURO_PYTHON_LIBS=numpy python3 -m arturo examples/wrappers/demo-numpy-words.art
```

可运行样例：`examples/wrappers/numpy-words.art`、`demo-numpy-words.art`、`statistics.art`、`demo-statistics.art`、`tk.art`、`demo-tk.art`。
