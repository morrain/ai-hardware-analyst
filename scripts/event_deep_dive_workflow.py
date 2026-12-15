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
1. 严格遵循 {SKILL_ROOT}/SKILL.md 第 0 节数据硬门禁：严禁编造股价、PE、市值或财务数字；查不到确切实时数值时标注 `[待物理行情API刷新]` 或“暂无最新公开数据”。
2. 所有提及的标的必须附带中文名与代码（如 `胜宏科技 (300476.SZ)`、`英伟达 (NVIDIA, NVDA.US)`）。
3. 凡引用公告、财报、法说会或新闻数据，必须附带本次检索到的真实 URL 或标注 `[来源: 官方披露/公开检索]`。
""".strip()

lenses = [
    {
        "role": "Fact & Guidance Analyst",
        "instruction": (
            f"你是【事实与指引拆解分析师】。请阅读 {SKILL_ROOT}/SKILL.md 第 0 节规则，并针对下方事件补充检索官方公告/财报/新闻细节。\n"
            "你的任务：\n"
            "1. 核实并补全核心财务/经营数据（同比/环比变化、订单金额、产能/Capex 指引、量产时间节点）。\n"
            "2. 梳理关键管理层表述或公告核心条款。\n"
            "3. 列出所有核实过的真实来源 URL。\n"
            "请输出精炼、结构化的事实清单，不要写空泛套话。"
        ),
    },
    {
        "role": "Supply Chain & Mapping Analyst",
        "instruction": (
            f"你是【产业链物理拓扑与三地映射分析师】。请阅读 {SKILL_ROOT}/references/value_chain_topology.md 与 {SKILL_ROOT}/tickers.json（必要时查阅对应市场参考文档）。\n"
            "你的任务：\n"
            "1. 定位该事件在 AI 硬件物理拓扑中的具体环节（算力芯片/CoWoS/HBM/光模块/CPO/PCB/液冷/800V电源等）及壁垒变化。\n"
            "2. 结合美股（需求指引）→ 台股（高频交货）→ A 股（份额弹性）的“时间错配”规律，评估对上下游的真实传导效应。\n"
            "3. 列出最直接受惠或承压的 A 股/台股/美股关联标的，说明各自核心关联逻辑与单柜/主营纯度；如需引用最新市值或 PE，必须现查或标 `[待物理行情API刷新]`。"
        ),
    },
    {
        "role": "Red Team Skeptic",
        "instruction": (
            "你是【Red Team 反方挑刺分析师】。你的唯一职责是挑战多头叙事、寻找证伪点与潜在陷阱。\n"
            "你的任务：\n"
            "1. 水分排查：这是真实需求爆发，还是单季偶发、一次性损益、会计口径变化，或下游“牛鞭效应”提前备货？\n"
            "2. 定价充分度：该消息是否早已被市场预期或股价提前透支（利好兑现/Sell the news）？\n"
            "3. 下行风险：是否存在出口管制、大客户砍单/切换方案（如铜退光进/CPO 替代）、良率爬坡不及预期或估值回撤风险？\n"
            "请给出尖锐、有理有据的反方质疑清单。"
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
1. 严格遵循 {SKILL_ROOT}/templates/event_monitoring.md 的四段式结构输出完整 Markdown 报告（包含：一、事件速览与核心数据快照；二、产业链交叉验证与水分排查；三、受惠 A 股标的业绩与估值敏感性测算；四、明确的操作决策建议）。
2. 在“二、产业链交叉验证与水分排查”与“四、主要风险点”中充分吸收 Red Team 的质疑，给出客观的水分判定（【真实爆发】/【单季偶发】/【概念炒作与利好兑现】）。
3. 数据截止时间统一写：截至 {as_of_date}。
4. 只输出最终 Markdown 报告正文，不要在前后添加多余寒暄。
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
