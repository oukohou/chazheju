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
# Recognize a complete reporting date. A different or additional date cannot
# inherit the finding just because the sentence also mentions September.
DEPOSIT_DATE = r"2026年(?:0?9月(?:末|底|30日)|第?[三3]季度末|[三3]季末)"
DEPOSIT_CLAIM = re.compile(
    r"(?:近[几些]?年(?:来)?[，,]?)?(?:(?:截至|到|在|于)?(?P<date>" + DEPOSIT_DATE + r")(?:的)?[，,]?)?"
    r"(?:全国|中国|我国)?(?:人民币)?(?:住户(?:人民币)?存款|居民(?:银行|人民币|储蓄)?存款|家庭存款)"
    r"(?:余额|总额|总量|规模|持续走高|持续上升|持续增长|，|,|已|已经|人民币)*"
    r"(?P<op>不超过|未超过|至多|未达到|不到|低于|不足|少于|不低于|至少|达到|达到了|达|超过|高于|为|是)"
    r"(?P<value>\d+(?:\.\d+)?)(?:万亿元(?:人民币)?|万亿人民币|万亿)"
    r"(?:[，,]同比(?P<direction>增长|上升|增加|下降|减少)(?P<yoy>\d+(?:\.\d+)?)[%％])?"
)


@dataclass(frozen=True)
class Finding:
    kind: str
    title: str
    reason: str


def deposit_finding(text, years):
    balance = "央行表 3 记载，2026 年 9 月末全国人民币住户存款余额为 175.2979 万亿元。"
    match = DEPOSIT_CLAIM.fullmatch(text.strip("，,。"))
    if not match or len(years) > 1:
        return Finding("unknown", "证据不足，无法确认这项存款说法", balance + "该时点余额同比增长 6.9%。这两项数据只说明期末余额及其同比变化。")
    value = Decimal(match["value"])
    op = match["op"]
    exact_date = match["date"]
    kind = "supported" if exact_date else "conditional"
    if op in ("为", "是"):
        places = len(match["value"].partition(".")[2])
        if value == DEPOSIT_BALANCE:
            meets = True
            comparison = "按原表换算，原句金额相符。"
        elif places < 4 and DEPOSIT_BALANCE.quantize(Decimal(1).scaleb(-places)) == value:
            meets = True
            comparison = "原句金额与原表按相同小数位四舍五入后的值相符。"
        else:
            meets = False
            comparison = f"把 {value} 万亿元作为该期末余额，与表中金额不符。"
        title = f"“存款余额为 {value} 万亿元”{'成立' if meets else '不成立'}"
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
        title = f"“存款{op} {value} 万亿元”{'成立' if meets else '不成立'}"
    same = True
    if match["yoy"]:
        percent = Decimal(match["yoy"])
        same = match["direction"] in ("增长", "上升", "增加") and percent == Decimal("6.9")
        comparison += f"报告的同比增幅为 6.9%，与原句{'一致' if same else '不一致'}。"
        title += f"，同比{'增幅相符' if same else '表述不符'}"
    if not (meets and same):
        kind = "contradicted" if exact_date else "conditional"
    if not exact_date:
        title = "若指 2026 年 9 月末，" + title
    if "持续" in text:
        title += "，持续走势证据不足"
        comparison += "一个期末余额和 6.9% 的同比增幅不能证明期间持续走高。"
        if kind != "contradicted":
            kind = "partial" if meets and same else "conditional"
    return Finding(kind, title, balance + comparison)


NINE_MONTHS = r"(?:前三季度|前[九9]个?月|1(?:月)?[—–~至到-]0?9月)"
TEN_MONTHS = r"(?:前(?:十|10)个?月|1(?:月)?[—–~至到-]10月)"


def retail_value_finding(text, matches):
    # Only compare a stated national total or growth rate for one known period.
    match = re.fullmatch(
        r"(?P<year>2025|2026)年(?P<period>" + NINE_MONTHS + "|" + TEN_MONTHS + r")[，,]?"
        r"(?:我国|中国|全国)?(?:社会消费品零售总额|社零(?:总额)?)"
        r"(?:(?:为|是)?(?P<total>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?P<unit>万亿元|亿元))?"
        r"(?:[，,]?同比(?P<direction>增长|下降)(?P<rate>\d+(?:\.\d+)?)[%％])?", text)
    if not match or not (match["total"] or match["rate"]):
        return None
    period = "9" if re.fullmatch(NINE_MONTHS, match["period"]) else "10"
    record = next((r for r in matches if r.year == match["year"] and "1—" + period + " 月" in r.text), None)
    if not record:
        return Finding("unknown", "证据不足，尚未收录该期间的社零数据", "现有记录没有覆盖原句指定的统计期间。")
    labels, kinds = [], []
    if match["total"]:
        total = re.search(r"总额为 ([\d,]+) 亿元", record.text)
        if total:
            observed = Decimal(total[1].replace(",", ""))
            if match["unit"] == "万亿元":
                observed /= 10000
            stated = Decimal(match["total"].replace(",", ""))
            # The source is in whole 亿元. Allow the displayed precision when
            # converting to 万亿元, while keeping comparisons exact otherwise.
            rounded = observed
            if match["unit"] == "万亿元" and stated.as_tuple().exponent > -4:
                rounded = observed.quantize(Decimal(1).scaleb(stated.as_tuple().exponent))
            agrees = stated == rounded
            kinds.append("supported" if agrees else "contradicted")
            labels.append(f"社零总额{'相符' if agrees else '不符'}")
        else:
            kinds.append("unknown")
            labels.append("社零总额证据不足")
    if match["rate"]:
        rate = re.search(r"同比增长 ([\d.]+)%", record.text)
        agrees = match["direction"] == "增长" and Decimal(match["rate"]) == Decimal(rate[1])
        kinds.append("supported" if agrees else "contradicted")
        labels.append(f"社零同比增速{'相符' if agrees else '不符'}")
    if "contradicted" in kinds:
        kind = "contradicted"
    elif "unknown" in kinds:
        kind = "partial" if "supported" in kinds else "unknown"
    else:
        kind = "supported"
    return Finding(kind, "，".join(labels), record.text)


def retail_finding(text, matches, records):
    value = retail_value_finding(text, matches)
    if value:
        return value
    period = r"(?:的)?" + NINE_MONTHS
    topic = r"(?:全国|我国|中国)?(?:社会消费品零售总额|社零)(?:的)?(?:同比)?增速"
    change = r"(?:却|已)?(?:有所)?(?P<direction>回落|放缓|下降|上升|加快)"
    both_periods = r"2025年" + period + r"(?:与|和|至|到)2026年" + period
    aligned = r"(?:2025年?(?:与|和|至|到)2026年(?:各自|同期)?" + period + "|" + both_periods + ")"
    match = re.fullmatch("(?:" + aligned + "[，,]?)?" + topic + change, text)
    if len(matches) >= 2 and all(r in matches for r in records[:2]):
        reason = "全国社零同比增速从 2025 年前三季度的 4.5% 降至 2026 年同期的 1.1%，下降 3.4 个百分点。"
        if match:
            down = match["direction"] in ("回落", "放缓", "下降")
            dated = text.startswith("2025")
            title = "社零增速回落成立" if down else "社零增速上升不成立"
            if not dated:
                return Finding("conditional", "若比较两年前三季度，" + title, reason)
            return Finding("supported" if down else "contradicted", title, reason)
        return Finding("unknown", "证据不足，无法确认原句的零售额或增速表述", reason + "这组比较只适用于这两个同期的增速。")
    return Finding("unknown", "证据不足，无法确认这项社零说法", matches[0].text + "还需核对原句的统计期间和指标。")


def reading_finding(text, matches):
    # These forms have an explicit year, national adult population and per-capita basis.
    match = re.fullmatch(
        r"(?P<combined>把纸书和电子书都算上[，,])?(?P<year>2018|2023)年(?:我国|中国|全国)"
        r"(?:成年人|成年国民)(?:平均|人均)(?:只)?(?:读了|阅读了|阅读)"
        r"(?P<count>\d+(?:\.\d+)?)本(?P<books>纸质书|纸质图书|电子书|书)", text)
    if match and (bool(match["combined"]) == (match["books"] == "书")):
        record = next(r for r in matches if r.year == match["year"])
        paper, digital = re.search(r"纸质图书 ([\d.]+) 本、电子书 ([\d.]+) 本", record.text).groups()
        expected = Decimal(digital if match["books"] == "电子书" else paper)
        if match["combined"]:
            expected += Decimal(digital)
        same = expected == Decimal(match["count"])
        category = "纸质书和电子书合计" if match["combined"] else match["books"]
        title = f"阅读量{'成立' if same else '不成立'}，人均{category}为 {expected} 本"
        return Finding("supported" if same else "contradicted", title, record.text)
    return Finding("unknown", "证据不足，无法确认原句的阅读量", matches[0].text + "这项调查按年份、人群和图书类型分别统计。")


def local_lookup(parts):
    claims = []
    all_sources = {}
    for part in parts:
        sources, findings = [], []
        compact = re.sub(r"\s+", "", part)
        years = set(YEARS.findall(compact))
        for terms, _, records in TOPICS:
            if not any(term in compact for term in terms):
                continue
            matches = [r for r in records if not years or r.year in years]
            if not matches:
                continue
            missing = sorted(years.difference(r.year for r in matches))
            if terms[0] == "住户存款":
                finding = deposit_finding(compact, years)
            elif terms[0] == "社会消费品零售":
                finding = retail_finding(compact, matches, records)
            elif terms[0] == "纸质书":
                finding = reading_finding(compact, matches)
            else:
                finding = Finding("unknown", "证据不足，无法确认原句的阅读方式或频次", matches[0].text + "调查统计的是接触过这种方式的人数占比。")
            if missing:
                finding = Finding("unknown", "证据不足，无法核对完整的跨年比较", "缺少 " + "、".join(missing) + " 年该指标的资料。" + finding.reason)
            findings.append(finding)
            for r in matches:
                source = {"title": r.title, "url": r.url, "snippet": r.text, "channel": "local"}
                if source not in sources:
                    sources.append(source)
                all_sources.setdefault((r.title, r.url), source)
        row = {"text": part, "query": "", "sources": sources, "status": "leads" if sources else "no_results",
               "note": "已查本地资料，未找到匹配主题和年份的记录。这句话仍需另找出处。"}
        if findings:
            finding = findings[0] if len(findings) == 1 else Finding(
                "unknown", "证据不足，无法确认这些指标之间的关系", "".join(f.reason for f in findings))
            row.update(kind=finding.kind, conclusion=finding.title, note=finding.reason)
        claims.append(row)
    return {"status": "local_evidence", "claims": claims, "warnings": [], "verdict": make_verdict(claims),
            "summary": "已拆句并查询本地官方资料，知乎实时搜索尚未配置。以下列出相关资料的时点和统计口径，供回到原文核对。"
                       if all_sources else "已拆句并查询本地官方资料，尚未匹配到可引用的记录。知乎实时搜索尚未配置，当前无法判断。",
            "sources": list(all_sources.values())}


def make_verdict(claims, assessment=None):
    excerpts = (assessment or {}).get("excerpts", [])
    conclusions = []
    for row in claims:
        if "conclusion" in row:
            reason = row["note"].removeprefix("本站收录资料核对：")
            conclusions.append(Finding(row["kind"], row["conclusion"], reason))
            continue
        sources = row["sources"]
        if sources:
            # interpret receives the entire input. With multiple claims or
            # competing interpretations it cannot assign one finding to a row.
            if len(claims) == 1 and len(excerpts) == 1:
                point = excerpts[0]
                if any(point["url"] == s["url"] and point["quote"] in s["snippet"] for s in sources):
                    reason = f"按检索摘要，知乎直答的解读是：{point['note']}\n摘要摘录：“{point['quote']}”。"
                    return {"title": "有摘要可对照，待核对原文", "reason": reason}
            quote = next((s["snippet"] for s in sources if s["snippet"]), "")
            if len(quote) > 80:
                quote = quote[:80] + "…"
            reason = ("检索摘要写道“" + quote + "”。还缺少能直接核实原句的原文证据。" if quote
                      else "检索只返回了相关标题，缺少可核对原句的正文或摘要。")
        else:
            reason = "现有资料中没有能核对这项说法的记录。"
        conclusions.append(Finding("unknown", "证据不足，暂不能确认这句话", reason))
    if len(conclusions) == 1:
        item = conclusions[0]
        return {"title": item.title, "reason": item.reason}
    kinds = {f.kind for f in conclusions}
    if "contradicted" in kinds:
        title = "整句不成立，有表述与原始数据不符"
    elif kinds == {"supported"}:
        title = "整句成立，各项表述均与原始数据相符"
    elif kinds <= {"supported", "conditional"}:
        title = "整句需要限定统计时点或比较期间"
    elif kinds == {"unknown"}:
        title = "证据不足，暂不能确认整句话"
    elif kinds.intersection({"supported", "partial"}):
        title = "部分说法有依据，整句仍缺证据"
    else:
        title = "整句证据不足，部分表述还需限定统计期间"
    reason = "\n".join(f"第{i}项：{f.title}。{f.reason}" for i, f in enumerate(conclusions, 1))
    return {"title": title, "reason": reason}
