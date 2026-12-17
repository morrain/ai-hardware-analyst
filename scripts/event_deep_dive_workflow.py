"""Multi-perspective event deep-dive workflow for ai-hardware-analyst.

Invoked via run_workflow(ScriptPath=..., Args={...}) when a market sentinel
detects a material event (CN announcement, TW early revenue, or US earnings/move).
"""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SKILL_ROOT = Path("/root/codes/ai-hardware-analyst")


def _get_arg(name: str, default=None):
    return args.get(name, default) if isinstance(args, dict) else default


event_title = _get_arg("event_title", "").strip()
if not event_title:
    raise ValueError("Args.event_title is required")

market = str(_get_arg("market", "CN")).upper()
tickers = _get_arg("tickers", [])
if isinstance(tickers, list):
    tickers_str = ", ".join(str(t) for t in tickers) if tickers else "未指定"
else:
    tickers_str = str(tickers) or "未指定"

event_summary = _get_arg("event_summary", "").strip()
if not event_summary:
    raise ValueError("Args.event_summary is required")

source_urls = _get_arg("source_urls", [])
if isinstance(source_urls, list):
    urls_str = "\n".join(f"- {u}" for u in source_urls) if source_urls else "暂无预设链接，请在检索后附带真实 URL"
else:
    urls_str = str(source_urls) or "暂无预设链接"

as_of_date = _get_arg("as_of_date") or datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")
output_path = _get_arg("output_path", "").strip()

shared_context = f"""
【事件名称】：{event_title}
【所属市场】：{market}
【核心标的】：{tickers_str}
【基准日期（北京时间）】：{as_of_date}
【哨兵捕获事实摘要】：
{event_summary}

【已知来源链接】：
{urls_str}

【硬性纪律】：
1. 严格遵循 {SKILL_ROOT}/SKILL.md 第 0 节数据硬门禁：严禁编造股价、PE、市值或财务数字；查不到确切实时数值时标注 `[待刷新]`，严禁空话凑数。
2. 所有提及的标的必须附带中文名与代码（如 `胜宏科技 (300476.SZ)`、`英伟达 (NVIDIA, NVDA.US)`）。
3. **增量优先与排版降噪**：只输出本次事件的真实增量与核心逻辑，严禁堆砌历史背景或重复铺陈台股/A 股固定老面孔；正文与表格中**严禁内嵌任何 URL**（尤其是 `vertexaisearch` 长重定向链接），仅使用简短角标如 `[1]`、`[SEC 8-K]`，并将 5–8 条核心一手源 URL 统一放在文末「参考出处」列表。
""".strip()

lenses = [
    {
        "role": "Fact & Guidance Analyst",
        "instruction": (
            f"你是【事实与增量拆解分析师】。请阅读 {SKILL_ROOT}/SKILL.md 第 0 节规则，针对下方事件核实核心一手数据。\n"
            "你的任务（总输出不超过 600 字）：\n"
            "1. 只提炼本次事件真正新增的财务/经营数据（同比/环比、对比一致预期的超/低幅度、订单金额、Capex/产能指引变化）。\n"
            "2. 梳理 2–3 条最关键的管理层增量表述或公告核心条款。\n"
            "3. 列出核实过的核心一手源 URL（最多 5 条，优先 SEC/官方 IR/主流财经）。\n"
            "严禁复述旧闻背景或写空泛套话。"
        ),
    },
    {
        "role": "Supply Chain & Mapping Analyst",
        "instruction": (
            f"你是【产业链物理拓扑与精准映射分析师】。请按需查阅 {SKILL_ROOT}/references/value_chain_topology.md 与 {SKILL_ROOT}/tickers.json。\n"
            "你的任务（总输出不超过 600 字）：\n"
            "1. 仅当美/台高频交货数据（如台股 MOPS 月营收）能直接印证或证伪本事件时，用 1–2 句话点明；严禁每篇重复铺全产业链营收表。\n"
            "2. 仅挑选 **2–4 只最直接受惠或承压的 A 股核心标的**（禁止固定铺 8–10 只老面孔），说清物理卡位、传导机制及最新公开 PE-TTM 区间/定价阶段；查不到实时数标 `[待刷新]`，严禁列出纯凑数空行。"
        ),
    },
    {
        "role": "Red Team Skeptic",
        "instruction": (
            "你是【Red Team 反方挑刺分析师】。你的唯一职责是挑战多头叙事、寻找证伪点与潜在陷阱。\n"
            "你的任务（总输出不超过 500 字，只列最尖锐的 2–3 条）：\n"
            "1. 水分排查：这是真实需求爆发，还是单季偶发、一次性损益、代采过账稀释毛利、或下游“牛鞭效应”提前备货？\n"
            "2. 定价充分度与下行风险：是否已充分透支（Sell the news）？是否存在出口管制、大客户砍单或技术路线替代风险？\n"
            "只给有硬数据支撑的尖锐质疑，不要泛泛而谈。"
        ),
    },
]

phase("Parallel Deep Dive")
log(f"Starting 3-lens deep dive for: {event_title} ({market})")

lens_results = await parallel(
    lenses,
    lambda lens: agent(
        f"{lens['instruction']}\n\n---\n{shared_context}",
        schema={"type": "string"},
        role=lens["role"],
    ),
)

phase("Synthesis & Decision Report")
log("Synthesizing final event monitoring report...")

synthesizer_prompt = f"""
你是资深全球 AI 硬件与半导体产业链首席投研分析师。
请阅读模板文件 {SKILL_ROOT}/templates/event_monitoring.md 与 {SKILL_ROOT}/references/event_calendar.md，将下方三位独立分析师的并行研判结果汇总为一篇完整、客观、可直接用于交易决策的 Markdown 报告。

【原始事件上下文】：
{shared_context}

---
【视角 1：事实与指引拆解】：
{lens_results[0]}

---
【视角 2：产业链物理拓扑与三地映射】：
{lens_results[1]}

---
【视角 3：Red Team 反方挑刺】：
{lens_results[2]}

---
【输出要求】：
1. 严格遵循 {SKILL_ROOT}/templates/event_monitoring.md 的增量决策简报结构，**全文字数严格控制在 2,500–4,000 字**，严禁复述旧闻背景或凑数扩写。
2. **白话交易指令**：取消固定枚举标签，直接在文首与第四节给出**同一句 ≤30 字的白话交易指令**（如“美股不追，早盘低吸低估值光模块/PCB，回避高估值液冷”）。
3. **精简映射与排雷**：第二部分台股 MOPS 仅在能直接印证/证伪本事件时用 1–2 句话带过，给出客观水分判定（`【真实爆发】`/`【单季偶发】`/`【概念炒作与利好兑现】`）；第三部分 A 股表仅列 **2–4 只最直接相关标的**，严禁出现“暂无数据”空行。
4. **纯净排版**：正文与表格中**严禁出现任何 `http/https` 长链接**，统一用角标 `[1]`、`[SEC 8-K]`，在文末「参考出处」列出 5–8 条核心一手源 URL。
5. 数据截止时间统一写：截至 {as_of_date}。只输出最终 Markdown 报告正文，不要在前后添加多余寒暄。
""".strip()

final_report = await agent(
    synthesizer_prompt,
    schema={"type": "string"},
    role="Chief Research Synthesizer",
)

if output_path:
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(final_report, encoding="utf-8")
    log(f"Saved report to {dest}")
    print(f"REPORT_PATH={dest}")

print(final_report)
