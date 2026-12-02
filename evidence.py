"""Topic retrieval over a small, dated collection of primary-source references."""

from dataclasses import dataclass
from decimal import Decimal
import re
from urllib.parse import quote


@dataclass(frozen=True)
class Record:
    title: str
    url: str
    year: str
    text: str


READING = "https://www.nationalreading.gov.cn/wzzt/2024qmyddh/cgfb/202404/t20240424_844854.html"
PBC = "https://cif.mofcom.gov.cn/cif/html/upload/20261123141508627_" + quote("2026年第三季度中国货币政策执行报告") + ".pdf#page=12"
NBS = "https://www.stats.gov.cn/sj/zxfb/"

# The text is an editorial summary. Each record points to the original publication.
TOPICS = [
    (("住户存款", "居民存款", "居民银行存款", "居民储蓄存款", "家庭存款", "居民人民币存款", "住户人民币存款"),
     "先确认时点、币种和单位。一个期末值和同比增幅可以确认该时点与上年同期的变化；判断逐月持续上升还需要逐月数据。",
     (Record("中国人民银行 · 2026 年第三季度货币政策执行报告，表 3", PBC, "2026",
             "2026 年 9 月末人民币住户存款余额为 1,752,979 亿元，约合 175.30 万亿元，同比增长 6.9%。"),)),
    (("社会消费品零售", "社零", "消费品零售总额"),
     "对齐统计期间，再区分零售额和增速。2025 年与 2026 年前三季度的同比增速分别为 4.5% 和 1.1%，相差 3.4 个百分点。",
     (Record("国家统计局 · 2026 年前三季度社会消费品零售总额", NBS+"202610/t20261019_1965614.html", "2026",
             "2026 年 1—9 月，全国社会消费品零售总额为 370,001 亿元，同比增长 1.1%。"),
      Record("国家统计局 · 2025 年前三季度社会消费品零售总额", NBS+"202510/t20251020_1961606.html", "2025",
             "2025 年 1—9 月，全国社会消费品零售总额同比增长 4.5%。"),
      Record("国家统计局 · 2026 年前十个月社会消费品零售总额", NBS+"202611/t20261116_1965839.html", "2026",
             "2026 年 1—10 月，全国社会消费品零售总额为 416,464 亿元，同比增长 1.0%。"))),
    (("纸质书", "纸质图书", "电子书", "读书量", "人均阅读量", "本书", "阅读量"),
     "确认统计对象是不是成年国民，以及原句讨论的是纸质书、电子书还是二者合计。",
     (Record("中国新闻出版研究院 · 第二十一次全国国民阅读调查，第二部分（三）", READING, "2023",
             "2023 年我国成年国民人均阅读纸质图书 4.75 本、电子书 3.40 本，两项合计 8.15 本。"),
      Record("中国新闻出版研究院 · 第十六次全国国民阅读调查，主要结论（三）",
             "https://www.nationalreading.gov.cn/ydzg/202503/t20250306_886606.html", "2018",
             "2018 年我国成年国民人均阅读纸质图书 4.67 本、电子书 3.32 本。"))),
    (("手机阅读", "手机读书", "听书", "有声阅读"),
     "检查接触某种阅读方式的人数占比。接触过、每天使用、以及人均使用时长是不同指标。",
     (Record("中国新闻出版研究院 · 第二十一次全国国民阅读调查，第二部分（二）", READING, "2023",
             "2023 年我国成年国民中，78.3% 进行过手机阅读，36.3% 进行过听书。"),)),
]


# Table 3 reports 1,752,979 亿元. Keep that precision for comparisons.
DEPOSIT_BALANCE = Decimal("175.2979")
YEARS = re.compile(r"(?<!\d)(?:19|20)\d{2}(?=年|[、/—–~至到和与及-](?:19|20))")
DEPOSIT_DATE = re.compile(r"2026年(?:0?9月(?:末|底|30日)|(?:第?三|第?3)季度末|[三3]季末)")
DEPOSIT_CLAIM = re.compile(
    r"(?:近[几些]?年(?:来)?|截至|到|在|于|的|，|,|(?:19|20)\d{2}年|(?:0?[1-9]|1[0-2])月"
    r"|(?:[1-9]|[12]\d|3[01])日|末|底|第?[一二三四1-4]季度|[一二三四1-4]季)*"
    r"(?:全国|中国|我国)?(?:人民币)?(?:住户(?:人民币)?存款|居民(?:银行|人民币|储蓄)?存款|家庭存款)"
    r"(?:余额|总额|总量|规模|持续走高|持续上升|持续增长|，|,|已|已经|人民币)*"
    r"(?P<op>不超过|未超过|至多|未达到|不到|低于|不足|少于|不低于|至少|达到|达到了|达|超过|高于|为|是)"
    r"(?P<value>\d+(?:\.\d+)?)(?:万亿元(?:人民币)?|万亿人民币|万亿)"
    r"(?:[，,]同比(?P<direction>增长|上升|增加|下降|减少)(?P<yoy>\d+(?:\.\d+)?)[%％])?"
)


def deposit_note(text, years):
    trend = "央行报告显示，2026 年 9 月末余额同比增长 6.9%。仅凭这个时点无法判断是否逐月或逐年持续走高。"
    match = DEPOSIT_CLAIM.fullmatch(text.strip("，,。"))
    if not match or len(years) > 1:
        return "表 3 记录全国人民币住户存款余额。请按原句的统计范围、金额和时点分别核对。" + trend
    value = Decimal(match["value"])
    op = match["op"]
    exact_date = DEPOSIT_DATE.search(text)
    if (not exact_date and (years or re.search(r"\d+月|[一二三四1-4]季", text))
            or len(re.findall(r"\d+月|[一二三四1-4]季", text)) > 1):
        return "这条记录只给出 2026 年 9 月末余额。原句的统计期间还需与该期末对齐。" + trend
    when = "按原句指定的时点，" if exact_date else "原句未标明具体日期。若指 2026 年 9 月末，"
    balance = "央行表 3 的全国人民币住户存款余额折合 175.2979 万亿元。"
    if op in ("为", "是"):
        places = len(match["value"].partition(".")[2])
        if value == DEPOSIT_BALANCE:
            comparison = "按原表换算，原句金额相符。"
        elif places < 4 and DEPOSIT_BALANCE.quantize(Decimal(1).scaleb(-places)) == value:
            comparison = "原句金额与原表按相同小数位四舍五入后的值相符。"
        else:
            comparison = f"把 {value} 万亿元作为该期末余额，与表中金额不符。"
    else:
        if op in ("超过", "高于"):
            meets = DEPOSIT_BALANCE > value
        elif op in ("未达到", "不到", "低于", "不足", "少于"):
            meets = DEPOSIT_BALANCE < value
        elif op in ("不超过", "未超过", "至多"):
            meets = DEPOSIT_BALANCE <= value
        else:
            meets = DEPOSIT_BALANCE >= value
        comparison = f"该时点金额{'满足' if meets else '不满足'}“{op} {value} 万亿元”的门槛条件。"
    if match["yoy"]:
        percent = Decimal(match["yoy"])
        same = match["direction"] in ("增长", "上升", "增加") and percent == Decimal("6.9")
        trend = f"报告列示该日余额同比增长 6.9%，与原句的同比表述{'一致' if same else '不一致'}。这项同比数据无法证明余额持续上升。"
    return when + balance + comparison + trend


def local_lookup(parts):
    claims = []
    all_sources = {}
    for part in parts:
        sources, notes = [], []
        compact = re.sub(r"\s+", "", part)
        years = set(YEARS.findall(compact))
        for terms, note, records in TOPICS:
            if not any(term in compact for term in terms):
                continue
            matches = [r for r in records if not years or r.year in years]
            if not matches:
                continue
            missing = sorted(years.difference(r.year for r in matches))
            if missing:
                notes.append("该指标缺少 " + "、".join(missing) + " 年的资料，无法核对完整的跨年比较。")
            if terms[0] == "住户存款":
                notes.append(deposit_note(compact, years))
            elif terms[0] == "社会消费品零售":
                other_period = re.sub(r"前三季度|前[九9]个?月|1(?:月)?[—–~至到-]0?9月", "", compact)
                if re.search(r"全年|半年度?|季度|\d+月|[一二三四五六七八九十]+月|前.{1,3}个月", other_period):
                    notes.append("原句涉及特定月份或统计期间。请逐项核对下面资料的起止月份，本地记录不足以确认该期间的增速变化。")
                elif all(r in matches for r in records[:2]):
                    notes.append("若比较 2025 和 2026 年各自 1—9 月，全国社零同比增速从 4.5% 降至 1.1%，下降 3.4 个百分点。这个比较只适用于上述两个同期累计值。")
                else:
                    notes.append("请对齐年份和月份，再核对的是零售额还是同比增速。仅一年的记录无法核对跨年增速变化。")
            else:
                notes.append(note)
            for r in matches:
                source = {"title": r.title, "url": r.url, "snippet": r.text, "channel": "local"}
                if source not in sources:
                    sources.append(source)
                all_sources.setdefault((r.title, r.url), source)
        claims.append({"text": part, "query": "", "sources": sources,
                       "status": "leads" if sources else "no_results",
                       "note": " ".join(notes) if notes else "已查本地资料，未找到匹配主题和年份的记录。这句话仍需另找出处。"})
    return {"status": "local_evidence", "claims": claims, "warnings": [],
            "summary": "已拆句并查询本地官方资料，知乎实时搜索尚未配置。以下列出相关资料的时点和统计口径，供回到原文核对。"
                       if all_sources else "已拆句并查询本地官方资料，尚未匹配到可引用的记录。知乎实时搜索尚未配置，当前无法判断。",
            "sources": list(all_sources.values())}
