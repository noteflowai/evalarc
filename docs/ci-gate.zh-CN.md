# 在拉取请求中拦截退化的检查项

总分上升时，原本通过的检查项也可能开始失败。`evalarc diff` 读取同一评测的两份
已保存结果，逐个配对用例与检查项；只要某个检查项的通过次数下降或消失，就返回失败。
支持 Inspect AI 日志、promptfoo `--output` JSON 和 JUnit XML（pytest、基于 pytest
的 DeepEval 及多数测试运行器）。它不会重新运行评测，也不调用模型。
[English](ci-gate.md)。

`evalarc diff` 与 GitHub Action 随 0.14.0 发布。如需在 Action 之外运行，请从 PyPI 安装固定版本：

```bash
python -m pip install evalarc==0.14.0
```

## 用已记录的结果试一试

[示例文件](../examples/results-diff/README.md)由 Inspect AI 0.3.268、promptfoo
0.123.1 和 pytest 8.4.2 基于脚本化回复生成，复现时无需模型密钥。在源码目录中运行：

```bash
evalarc diff examples/results-diff/inspect/baseline.json \
  examples/results-diff/inspect/current.json --output inspect-diff
```

命令退出码为 **1**：Inspect 的 match accuracy 从 0.625 升至 0.8125，但当前版本在两个
epoch 中都对重复订单退款（`refund-duplicate` 退化），`cancel-pending` 的精确匹配只在
一半 epoch 中通过（`less_reliable`）。promptfoo 示例的通过率保持 75%，失败的却换成了
另一项测试；JUnit 示例把一个原本通过的检查变成了跳过。

`--output` 会新建目录，写入 `diff.json`、`summary.md`、离线 `index.html` 以及两份输入的
逐字节副本；`diff.json` 记录了它们的 SHA-256，审阅者可以复算同一比较。

## 哪些变化会导致失败

| 变化 | 含义 | 是否失败 |
| --- | --- | --- |
| `regressed` | 以前通过，当前所有尝试都未通过 | 是 |
| `less_reliable` | 通过率下降，但仍有尝试通过 | 是 |
| `unassessed` | 以前通过，当前只有错误或跳过；或者 Inspect 样本、promptfoo provider、JUnit testcase（`<error>`）出错且该用例没有任何已评估的尝试 | 是 |
| `less_covered` | 当前已评估的尝试次数少于基线，通过率不能算作不变或提升 | 是 |
| `removed` | 当前运行缺少该检查项或用例 | 是 |
| `improved` | 通过率上升 | 否 |
| `added` | 当前运行新增 | 否 |

状态不是 `success` 的 Inspect 当前日志同样判为失败。以更少 epoch 重新运行或丢失样本时，
门禁以 `less_covered` 失败，直到尝试次数与基线一致或提交新的基线；通过率下降时仍优先报告
`regressed` 或 `less_reliable`。删除一个失败的检查项也会失败，
否则删掉它就能让门禁变绿。退出码：**0** 无检查项丢失通过，**1** 至少一项丢失，
**2** 文件无法读取或无法比较（格式不同、Inspect 任务名不同、没有样本、格式错误、
Inspect 样本在同一 epoch 中重复、Inspect 样本不是对象或没有整数/字符串 id、promptfoo 结果行重复、JUnit testcase 没有 name、Inspect `.eval` 归档成员不是有效 JSON 或其 header.json 不是对象）。同一 epoch 中重复出现的样本 ID（整数 `7` 与字符串
`"7"` 视为同一 ID）会以退出码 2 报告并给出样本与 epoch：若把副本算作额外尝试，会夸大覆盖并
掩盖 `less_covered`。这类日志通常来自手工合并、拼接或编辑；请用
`inspect log dump LOG.eval > LOG.json` 重新导出，或重新运行评测。同一 ID 出现在不同 epoch
是正常的重复尝试。同一样本 ID 出现多次且任一副本的 `epoch` 为 null、布尔值、字符串或其他非整数类型，或整数 epoch 与缺失 epoch 混用时，同样以退出码 2 报告（`duplicate sample ... without a valid epoch`），因为副本无法与额外尝试区分；此前它们会被算作额外尝试，丢失 epoch 的重跑可能通过门禁。没有 epoch 但 ID 不同的样本仍按单次尝试读取。同一 ID 的所有副本都缺少 `epoch` 键（旧版导出）时仍按多次尝试读取，与以前相同，此时无法发现覆盖丢失。
每个 Inspect 样本都必须是 JSON 对象，且 `id` 为整数（不能是布尔值）或字符串，允许空字符串。样本按 ID 在两次运行间配对，因此缺少可用 ID 的样本会以退出码 2 报告，并给出它在日志中从 0 开始的位置（`.eval` 归档按排序后的 `samples/*.json` 顺序）和收到的类型，例如 `Inspect log sample at position 3 has an invalid id None (null)` 或 `Inspect log sample at position 3 is not an object (got array)`；缺少 id 键时显示为 `invalid id missing (missing)`。此前，缺失、null、布尔、浮点或结构化 ID 会以虚构的用例名（如 `None`）参与比较，或以内部错误信息（如 `'id'`）失败；现在一律退出 2。请用 `inspect log dump LOG.eval > LOG.json` 重新导出，或修复导出程序。Python 调用 `load_results` 时会收到 `ValueError`。
promptfoo `--output` 文件中同一结果行（相同的 `testIdx`、`promptIdx` 与 provider）出现两次时，
同样以退出码 2 报告，并给出该行及其测试名。promptfoo `--repeat` 会给每次重复分配新的
`testIdx`，因此重复运行仍按同一测试的多次尝试读取；`testIdx` 未变的行是合并、拼接或编辑留下的
副本，若计入会夸大尝试次数与通过率。请用 `promptfoo eval --output` 重新导出（或在经过审阅的
提交中删除副本行）后再比较。没有整数 `testIdx` 的行不做此检查，`testIdx` 被改过的副本也无法发现。
JUnit `<testcase>` 的 `name` 属性缺失、为空或只有空白时，同样以退出码 2 报告，并给出所属套件和该 testcase 在套件内从 0 开始的位置；没有名称的套件显示为 `(unnamed suite)`，例如 `JUnit testcase at position 0 in suite 'corpus' has no name attribute`。没有名称的 testcase 无法在两次运行间配对。此前同一套件中所有无名 testcase 会得到同一个虚构 ID（如 `corpus::None`）并合并为一个检查项，失败从一个无名 testcase 移到另一个时会被读作不变，门禁通过。请让测试运行器带测试名重新导出，或修复报告程序使每个 `<testcase>` 都有 `name`，然后再比较。classname 与 name 都相同且非空的 testcase 仍按同一检查项的多次尝试读取。嵌套 `<testsuite>` 中的 testcase（包括单个根 `<testsuite>` 下的嵌套套件）与其他检查项一样参与比较，ID 取 `classname`，没有时取直接包含它的套件名；此前根 `<testsuite>` 下嵌套套件中的 testcase 会被静默跳过，其中的退化无法使门禁失败。
Inspect `.eval` 归档中有成员无法读取时，同样以退出码 2 报告，不创建 `--output` 目录，也不追加 Markdown。错误信息给出归档文件名和成员名；成员名与样本 ID 一样加引号并转义显示，控制字符不会原样输出到终端（ESC 显示为 `\x1b`），显示长度超过 80 个字符的名称会被截断并以 `...` 结尾。`header.json` 或 `samples/*.json` 成员不是有效的 UTF-8 JSON 时给出下面第一条信息，`header.json` 不是 JSON 对象时给出第二条：

```text
evalarc: current.eval member 'header.json' is not valid JSON: Expecting value: line 1 column 1 (char 0). Re-export the log from Inspect (inspect log dump LOG.eval > LOG.json) or rerun the evaluation instead of editing the archive.
evalarc: current.eval member 'header.json' must be a JSON object (got array): the archive is not a usable Inspect log. Re-export it from Inspect or rerun the evaluation.
```

此前只会输出解码位置或 Python 内部错误（如 `list indices must be integers or slices, not str`）。恢复方法：用 `inspect log dump LOG.eval > LOG.json` 转换归档；若 Inspect 也无法读取，则重新运行评测。一个损坏的成员会使整个输入被拒绝。能解析但不是对象的样本成员仍报告 `sample at position N is not an object`。
2 表示流水线本身有问题，不是退化。

## 回归语料

`tests/test_feature_cb4fe5a9ab91.py` 用小型合成输入（对内置示例的编辑和手写的 JUnit XML）固定门禁对每类缺失或不可用证据的处理。每个用例同时经过 `load_results` + `diff` 与 `evalarc diff`，下表即命令当前的行为：

| 类别 | 合成输入变化 | 类型或错误 | 门禁 |
| --- | --- | --- | --- |
| 对照 | 两份 Inspect 日志相同 | 无 | 通过（退出 0） |
| 新增检查 | 当前新增一个通过的评分器 | `added` | 通过（退出 0） |
| 删除检查 | 当前去掉一个原本通过的评分器 | `removed` | 失败（退出 1） |
| 覆盖不等 | 3 个通过的 epoch 变为 1 个 | `less_covered` | 失败（退出 1） |
| 仅跳过 | 一个原本通过的 JUnit 测试被跳过，其余不变 | `unassessed` | 失败（退出 1） |
| 格式错误 | Inspect 样本不是对象或缺少 id；promptfoo `promptIdx` 为列表 | `is not an object`、`has an invalid id`、`invalid promptIdx` | 不可用（退出 2） |
| 重复 ID | 同一 Inspect 样本与 epoch 出现两次；id `7` 与 `"7"`；同一 Inspect 样本以 null epoch 出现两次；promptfoo 相同 `testIdx`、`promptIdx` 与 provider 出现两次 | `duplicate sample`、`without a valid epoch`、`duplicate result` | 不可用（退出 2） |
| 重复 ID（对照） | promptfoo `--repeat` 行使用新的 `testIdx` | 无，按额外尝试读取 | 通过（退出 0） |
| 不可比较 | Inspect 任务名不同；Inspect 对 JUnit | `not comparable: task`、`different formats` | 不可用（退出 2） |
| 未完成 | 基线或当前 Inspect 状态为 `error` | `baseline_incomplete` 或 `current_incomplete` | 失败（退出 1） |

摘要标题同样给出原因：删除、覆盖减少或跳过时为 `N check(s) lost passes or coverage`，未完成的运行为 `the baseline run is incomplete` 或 `the current run is incomplete`。另有一个不变量测试确认：凡是丢失、缺少或不可用证据的用例都不会通过门禁。输入均为合成数据，只固定 EvalArc 的分类规则，不代表真实导出，也不衡量误报率。运行：

```bash
python -m pytest -q tests/test_feature_cb4fe5a9ab91.py
```

## 采样噪声标注

一次评测只是一次抽样。检查项记录了多次尝试（Inspect epoch、promptfoo repeat、重复的
JUnit 用例）时，若至少一侧出现了通过与失败并存的实际波动，且两侧通过比例的 95% Wilson
区间重叠，`diff` 会把该变化标为**在采样噪声内**：现有尝试次数不足以把它与重复采样波动
区分开。`diff.json` 在对应变化上写入 `within_sampling_noise`，顶层写入
`blocking_changes_within_sampling_noise`；`summary.md`、`index.html` 和命令行输出会重复
这一计数。

这是描述性标注，不是显著性检验，**不会放宽门禁**：被标注的退化仍然退出 1。全部通过
变为全部失败是该尝试次数下最强的信号，永远不会被标为噪声。要确认被标注的变化，请增加
每个检查项的尝试次数（Inspect `--epochs`、promptfoo `--repeat`）。这对应“收益必须超过
评测噪声才值得采纳”的做法。

## 门禁失败原因

至少有一个变化阻断门禁时，`summary.md` 与 `index.html` 都会在变化表之后加上
“Why the gate failed”一节：逐条给出阻断类型、是否在采样噪声内、第一次失败的已记录尝试
（`removed` 行显示基线尝试，`less_covered` 行显示已评估次数），以及数值阈值和两份输入
SHA-256 的前 12 位。两者使用同一组行；`summary.md` 沿用变化表的行数上限，`index.html`
列出全部阻断行。这一节只解释结果，不改变门禁、退出码或 `diff.json`；没有阻断变化时不出现。

## 留出集：改动是否泛化

若改动是针对部分评测用例调出来的，仅凭这些用例无法说明它在别处也有帮助。用一个小 JSON
文件声明哪些用例在改动过程中**没有**被查看：

```json
{
  "schema_version": "evalarc.case-split.v1",
  "held_out": ["status-*", "address-change"]
}
```

条目可以是精确用例 ID 或 glob 模式；每个条目必须匹配至少一个用例，且至少保留一个调优用例。
运行 `evalarc diff ... --held-out split.json`，按分区比较检查尝试通过率并给出状态：

| 状态 | 含义 |
| --- | --- |
| `held_out_regressions` | 留出用例中有检查项丢失通过或覆盖 |
| `generalizes` | 留出用例的提升超出采样噪声（95% Wilson 区间不重叠） |
| `overfitting_signal` | 调优用例的提升超出噪声，留出用例没有 |
| `held_out_gain_within_noise` | 留出用例有提升，但现有尝试次数不足以与噪声区分 |
| `no_measurable_gain` | 两个分区都没有超出噪声的提升 |

在已记录的示例中，三个留出用例的通过尝试从 8/12 升到 12/12，12 次尝试不足以判定超出噪声，
状态为 `held_out_gain_within_noise`。拆分文件会以 `split.json` 复制到输出目录，
SHA-256 记录在 `diff.json` 中。拆分的独立性取决于声明本身：EvalArc 无法确认改动者没有看过
留出结果。请把留出用例排除在作者或调优循环读取的文件、日志和失败记录之外，并只在经过审阅的
提交中修改拆分。

## 调度层泄露扫描

`--harness 路径 ...` 在提示词、技能、指令和工具描述文件（或目录；跳过隐藏项和二进制文件）中
查找逐字复制的用例输入与参考答案。匹配忽略大小写和空白，短于 `--leak-min-chars`（默认 12）
的字符串不计。输入取自 Inspect 样本输入与 promptfoo 测试变量；参考答案取自 Inspect target
与正向 promptfoo 断言值（跳过 `not-*` 与代码断言）。JUnit 报告两者都没有，因此不扫描。
改写或编码后的复制无法检测，共用短语也可能是正常的，请逐条审阅。

## 要求泛化

`--require-generalization`（需要 `--held-out`）额外要求状态为 `generalizes`，且调度层中
没有留出用例文本，否则门禁失败。不加该选项时，留出与泄露部分仅供参考，退出码不变。
GitHub Action 对应输入为 `held-out`、`harness`（空格分隔）和 `require-generalization`，
输出为 `generalization-state` 和 `leakage-hits`。调优之前，可先用
[`evalarc eval-health`](eval-health.zh-CN.md) 检查评测本身；要复核调优循环的每一步，请用
[`evalarc hillclimb-review`](hillclimb-review.zh-CN.md)。

## 能力套件与回归套件

用例清单（[`eval-health` 用例清单](eval-health.zh-CN.md#用例来源)，也可由
`review-inputs --write-manifest` 生成）的条目可以声明 `"suite": "capability"` 或
`"suite": "regression"`。加上 `--cases cases.manifest.json` 后：每个变化的检查都会标出所属套件；
`diff.json` 新增 `suites`，按套件给出基线与当前的[用例级试验](eval-health.zh-CN.md#用例级试验passk-与-passk)
（只在该套件的用例上计算 pass@k 与 pass^k）、当前运行中未能每次试验都成功的回归用例
（`regression_failures`：失败、未评估或缺失），以及未声明套件的用例。默认门禁不变：所有检查照常比较，
能力用例的检查少通过仍会导致失败。

`--require-regression-suite`（需要 `--cases`）额外要求每个回归用例在当前运行的每次试验中都成功，
否则门禁失败。这比与基线比较更严格：基线上就已失败的回归用例同样会导致失败，因为回归套件应接近
100% 通过。请在回归套件全部通过后再开启它，并把稳定通过的能力用例（`graduation_candidates`）移入回归套件。
清单会以 `cases.json` 复制到输出目录，`evalarc verify` 会重算套件部分和门禁。不加 `--cases` 写出的目录
不变，因此旧目录仍能验证；加了 `--cases` 的目录需要 0.19.0 或更高版本才能验证。清单中没有任何回归用例时，`--require-regression-suite` 以退出码 2 报错，而不是空检查通过。清单条目按 glob 匹配不到任何用例时，还会匹配 ID 与之完全相同的用例，因此 `test_policy[refund]` 这类 pytest ID 不需要转义 glob 字符。仓库示例可用 `examples/results-diff/inspect/suites.json` 试运行。GitHub Action 对应输入为
`cases` 和 `require-regression-suite`，输出为 `regression-failures`。

## 误触发与漏触发、fail-to-pass 与影响程度

同一份 `--cases` 清单还可以声明[用例属性](eval-health.zh-CN.md#用例来源)：`expect_action`、`expect_change`、`impact`、
`owner`，不声明套件也可以。变化的检查会带上所属用例的属性，`diff.json` 新增 `case_attributes`：

- `behavior`：基线与当前的漏触发率（`act` 用例失败）和误触发率（`abstain` 用例失败）。在仓库自带的 Inspect 示例上使用
  `examples/results-diff/inspect/attributes.json` 时，误触发从 66.7% 降到 33.3%，漏触发却从 0% 升到 25%：这次改动可能只是
  移动了阈值，而不是提高了判断力（只有 5 个用例，下结论前请先读对话记录）。`abstain` 用例的检查少通过时，默认门禁本来就会失败。
- `blocking_by_impact`：带 `impact` 或 `owner` 的阻断变化，按 `critical`、`high`、`normal`、`low`、未声明排序；
  门禁判定不受影响程度左右。
- `expected_changes`：编码智能体的验收约定。`fail_to_pass` 用例在当前运行的每次试验中都成功才算已修复；`pass_to_pass`
  用例在基线上每次都成功、当前却不再如此（有失败、未评估或缺失的试验，或试验次数变少）即算被破坏。基线上就已通过的
  `fail_to_pass` 用例（标注可能有误）和基线上未通过的 `pass_to_pass` 用例也会列出。

`--require-f2p`（需要 `--cases`）额外要求所有 `fail_to_pass` 用例都已修复且没有 `pass_to_pass` 用例被破坏，否则门禁
失败；没有任何 `fail_to_pass` 用例时退出 2。pytest 或 JUnit 的 ID 可以精确匹配，例如
`evalarc diff examples/results-diff/junit/baseline.xml examples/results-diff/junit/current.xml --cases examples/results-diff/junit/cases.json --require-f2p`：
大额退款的修复已完成，但另外两个测试被破坏，因此门禁失败。不声明这些字段时，报告和门禁都不变。清单声明了用例属性、或使用了 `--require-f2p` 的目录，
需要 0.21.0 或更高版本才能验证。首个匹配的条目生效：带属性的条目所匹配的用例若都已被前面的条目占用，命令退出 2，因此请把具体条目放在 glob 之前。GitHub Action 对应输入为 `require-f2p`。

## 保质降本

评测接近饱和时，有用的改动往往是质量不变、成本更低：更小的模型、更低的思考强度、更短的提示词
或更好的提示词缓存。`diff.json` 始终包含 `usage` 部分，给出两次运行都存在的用例上、源工具记录的
每次尝试平均用量：`cost_usd`（Inspect `model_usage.*.total_cost`、promptfoo `cost`）、
`total_tokens`/`input_tokens`/`output_tokens`/`cached_input_tokens`/`reasoning_tokens`，以及
`duration_seconds`（Inspect 样本 `working_time`、promptfoo `latencyMs`、JUnit 测试 `time`）。
缺失值保持未知，绝不按零计；每项都注明有多少次尝试记录了它。记录了成本或 token 时，
Markdown 与 HTML 报告会增加“Cost and usage”部分。

`--max-cost-ratio R` 增加一道门禁：当前每次尝试的平均用量不得超过基线的 `R` 倍（`1.0` 表示
不增加，`0.5` 表示至少减半）。质量门禁照常生效，更便宜但丢失检查项的运行仍然失败。
`--cost-metric auto`（默认）优先用记录的成本，否则用总 token；也可指定 `cost`、`tokens`、
`duration`。所选指标在任一匹配尝试上缺失，或基线均值为零时，命令退出 2，而不是猜测。
GitHub Action 对应输入为 `max-cost-ratio`、`cost-metric`、`transcript-metrics`，输出为 `cost-ratio`。

质量不变，Agent 的轮次却可能翻倍。对 Inspect 日志，`--transcript-metrics` 统计每次尝试记录的消息，在
`usage` 中加入 `n_turns`（生成的 assistant 消息数，不含样本输入中的少样本消息）、`n_tool_calls`、`n_messages` 和 `n_error_retries`，并可用
`--cost-metric turns` 或 `tool_calls` 设门禁，例如
`evalarc diff baseline.json current.json --transcript-metrics --max-cost-ratio 1.2 --cost-metric turns`。
promptfoo 与 JUnit 不记录对话过程，这些指标保持未知，按轮次或工具调用设门禁时退出 2。不加该选项时
`usage` 与所有报告都不变；加了该选项写出的目录会记录 `transcript_metrics`，需要 0.21.0 或更高版本才能验证。
支持的导出格式不含流式时间戳，因此不报告首 token 时延和每秒输出 token 数。

EvalArc 不为 token 定价。不同模型的分词器和价格不同，换模型时请优先比较记录的成本。
JUnit 时长测的是测试本身，可能不包含 Agent。比值来自各一次运行，没有区间；差距较小时请重复运行。

Inspect 的 `C`、`true` 或不低于 `--threshold`（默认 1.0）的数值视为通过；`I`、`N`、
`P` 视为未通过。错误与跳过记为未评估。`.eval` 归档使用 zstd，Python 3.14 起可直接读取；
更早版本请使用 `--log-format json`，或运行 `inspect log dump LOG.eval > LOG.json`。

## 使用 GitHub Action

```yaml
- uses: noteflowai/evalarc@v0.14.0 # 或完整的提交 SHA
  with:
    baseline: evals/baseline.json
    current: results/current.json
```

Action 在虚拟环境中安装自身版本的 EvalArc，把摘要追加到作业摘要，并输出
`gate-passed`、`blocking-changes` 和 `report`。输入项、基线来源（提交到仓库的基线或
在同一作业中评测基础分支）以及拉取请求评论的写法见[英文说明](ci-gate.md#use-the-github-action)。

## 局限

比较信任各工具记录的通过/失败与分数，不重新评分，也不认证文件来源。匹配依据记录的
标识：重命名 promptfoo 测试描述或 Inspect 样本 ID 会显示为一项删除和一项新增。默认阈值下，
低于满分的数值都算未通过，因此 0.9 降到 0.6 不会被报告；需要时请降低 `--threshold`。

`summary.md` 中的运行状态、主指标名、变化表里的用例与检查标识，以及调度层泄露表（文件、用例、
匹配文本）都放在单行代码片段内转义：竖线写作 `\|`，反引号改为撇号，换行（含回车）改为空格，
伪造的值无法添加标题或“通过”结论。`eval-health` 与 `judge-score` 的 Markdown 摘要同样把文件、
用例、检查和裁判模型名以及发现说明中嵌入的值放进代码片段（GitHub 不会在代码片段内自动生成链接），发现说明压成一行并对 Markdown/HTML 标点加反斜杠。HTML 报告
会转义所有值。`diff.json` 等机器可读结果保留原始值；转义只保护渲染出的摘要，不校验也不修改证据。`eval-health` 的发现说明只生成一次，
因此 `health.json` 中供人阅读的 `message`/`detail` 文本带有相同的代码片段反引号；它们引用的结构化字段仍保留原始值。
