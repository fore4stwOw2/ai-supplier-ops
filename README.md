# LensOps · AI 模型供应商接入与运营管理

[![CI](https://github.com/fore4stwOw2/ai-supplier-ops/actions/workflows/ci.yml/badge.svg)](https://github.com/fore4stwOw2/ai-supplier-ops/actions/workflows/ci.yml)

LensOps is a local workbench for reviewing AI video model suppliers. It turns supplier questionnaires into a capability matrix, keeps measured evidence separate from supplier claims, and compares quotas with business thresholds. It also previews model discount imports and blocks ambiguous matches before applying a batch. The demo uses in-memory data and Python's standard library so the full workflow runs locally.

供应商说能返回上游任务 ID，实测却只拿到一个代理编号。客户遇到生成失败时，团队拿什么追查上游日志？

LensOps 把视频模型接入时的**供应商答复、实测依据、配额缺口和报价变更**放在同一个工作台里。产品经理判断能否试接，技术同事核对接口行为，商务同事确认报价具体对应哪条资源。

![四家虚构供应商的核验矩阵，弦月引擎的上游任务 ID 和映川视觉的用量明细存在答复冲突](assets/demo.png)

## 在本地体验

需要 Python 3.10 或更高版本。运行时仅使用 Python 标准库和浏览器，无需飞书账号或模型服务。

```bash
git clone https://github.com/fore4stwOw2/ai-supplier-ops.git
cd ai-supplier-ops
python3 app.py
```

打开 [127.0.0.1:8765](http://127.0.0.1:8765) 或 [localhost:8765](http://localhost:8765)。端口占用时可用 `python3 app.py --port 0`，再打开终端显示的地址。所有标签页共享本次进程的内存数据。点击「重置数据」恢复初始样例，Ctrl+C 结束演示。

## 三个可以动手验证的场景

### 1. 供应商答复变了，谁能改变实测结论？

在「接入评估」选「答复冲突」，打开弦月引擎的「上游原始任务 ID」。问卷勾选了支持，实测只能拿到代理编号。打开该供应商的「查看问卷」，取消勾选该项并保存。冲突消失，但实测仍然失败，接入仍受阻。

切换到「仅 P0」，再打开该单元格。模拟上游修复后的复测，把结论改为「通过」，填写依据并保存。弦月引擎达到 6/6，进入「可试接」。这时旧问卷和新实测又出现分歧，仍可追查。

### 2. 把一行问卷拆成 14 项能力

导入 [问卷样例](examples/survey.csv)，检查解析出的 120 RPM、20 QPS 和 500 个素材组，再保存。新供应商声明支持全部六项必需能力，实测进度从 0/6 开始。切换到「配额对照」查看业务峰值，将任务并发从 50 改为 30，状态会从「待核验」变为「接入受阻」。

### 3. 同一模型有两种资源，一条报价该改哪一行？

在「模型报价」选「冲突样例」并预览。第一行同时匹配标准和高速两条资源，第二行可以定位，但整批暂停。为第一行补上「标准」后再次预览，检查折扣从 0.86 调整到 0.8。确认应用，再次预览应显示 0 行待更新。

![同一报价命中标准和高速两条资源，工作台给出候选并阻止整批应用](assets/pricing.png)

## 产品取舍

| 决策 | 依据 | 代价与处理 |
| --- | --- | --- |
| 对外一次填写，对内逐项核验 | 供应商只需提交一行，技术同事可以按能力横向比较 | 多选无法区分漏填和明确拒绝。保留「未勾选」提示，独立记录实测 |
| 六项 P0 决定试接资格 | 任务追踪、用量核算和素材复用等约束无法靠其他能力抵消 | P1、P2 的问题单独展示，首期排序由具体业务决定 |
| 配额单独比较 | 并发、每分钟创建数、每秒查询数的单位和业务含义不同 | 公开版要求补齐五个数值，无法确定的数量留给人确认 |
| 一行歧义暂停整批报价 | 同一模型可以同时有不同渠道、资源和折扣 | 多一次人工确认，换取逐行可核对的变更计划 |

## 基线与公开版

项目从飞书多维表格上的视频模型供应商接入、问卷回流和模型折扣维护流程整理而来。公开版由作者与 Codex 协作整理，沿用两组问卷选项、14 项能力、6 项 P0、5 项配额及报价匹配规则。为方便独立体验，新增浏览器工作台、接入建议、模拟台账和版本校验。

示例中的供应商、模型、折扣、配额门槛和实测记录均为虚构。核验由人记录，程序根据结果计算建议。演示用 CSV 和内存台账替代内部飞书读写，范围限于供应商侧。当前版本只保留每项的最新核验，按供应商维度比较能力，报价则精确到模型与资源。线上审批、历史审计和跨系统同步属于原业务环境的独立环节。

本地服务只监听 `127.0.0.1`，接受当前端口的 `127.0.0.1` 和 `localhost` 两种 Host。提交时，Origin 必须与本次请求的协议、主机和端口一致。请求体上限为 128 KiB，响应带 CSP、`X-Content-Type-Options` 与 `Referrer-Policy`。

[查看规则、数据格式与实现边界](docs/design.md) · [核验逻辑](assessment.py) · [问卷回流](survey.py) · [报价匹配](pricing.py) · [工作台服务](app.py)

## 目录结构与架构入口

- `app.py` 启动本地 HTTP 服务并维护进程内工作区状态。
- `assessment.py` 和 `survey.py` 定义能力、配额、问卷映射与核验规则。
- `pricing.py` 负责报价 CSV 的匹配、消歧、预览和整批应用。
- `web/` 提供无构建步骤的浏览器工作台。
- `test_workflows.py` 覆盖领域规则，`test_http.py` 覆盖 HTTP 边界。

数据流和取舍见 [设计说明](docs/design.md) 中的 Mermaid 架构图。

## 验证

运行 `python3 -m unittest -v`。测试覆盖问卷映射、实测隔离、配额门槛、报价消歧、重复执行、多标签页过期预览和 HTTP 边界。用例见 [test_workflows.py](test_workflows.py) 与 [test_http.py](test_http.py)。
