"""Specification constants for the WeChat layout sheet."""
from __future__ import annotations

ARTIFACT_KIND = "可粘贴排版HTML"
MODEL_TASK = "基于用户稿件生成有实际排版结构的HTML并核对事实"
DIFFERENCE = "公众号排版"

REPORT_PREFIX = "WL-"
SCHEMA_VERSION = "0.2"
POLICY_VERSION = "WL-POL-2026.4"

KIND_LEAD = "lead"
KIND_BODY = "body"
KIND_QUOTE = "quote"
KIND_LIST = "list"
KIND_FIGURE = "figure"
KIND_CALLOUT = "callout"
KINDS = (KIND_LEAD, KIND_BODY, KIND_QUOTE, KIND_LIST, KIND_FIGURE, KIND_CALLOUT)
KIND_LABELS = {
    KIND_LEAD: "导语",
    KIND_BODY: "正文",
    KIND_QUOTE: "引用",
    KIND_LIST: "清单",
    KIND_FIGURE: "图注",
    KIND_CALLOUT: "提示块",
}

BLOCK_HEADING = "heading"
BLOCK_PARAGRAPH = "paragraph"
BLOCK_QUOTE = "quote"
BLOCK_LIST = "list"
BLOCK_FIGURE = "figure"
BLOCK_KINDS = (BLOCK_HEADING, BLOCK_PARAGRAPH, BLOCK_QUOTE, BLOCK_LIST, BLOCK_FIGURE)
BLOCK_LABELS = {
    BLOCK_HEADING: "小标题",
    BLOCK_PARAGRAPH: "段落",
    BLOCK_QUOTE: "引用",
    BLOCK_LIST: "清单",
    BLOCK_FIGURE: "图注",
}

VERDICT_SUPPORTED = "supported"
VERDICT_UNVERIFIED = "unverified"
VERDICT_CONFLICT = "conflict"
VERDICTS = (VERDICT_SUPPORTED, VERDICT_UNVERIFIED, VERDICT_CONFLICT)
VERDICT_LABELS = {
    VERDICT_SUPPORTED: "来源支撑",
    VERDICT_UNVERIFIED: "待补来源",
    VERDICT_CONFLICT: "来源冲突",
}

TERM_REPLACED = "replaced"
TERM_REMOVED = "removed"
TERM_KEPT = "kept_quoted"
TERM_ACTIONS = (TERM_REPLACED, TERM_REMOVED, TERM_KEPT)
TERM_LABELS = {
    TERM_REPLACED: "改写",
    TERM_REMOVED: "删除",
    TERM_KEPT: "原文保留并标注",
}

SECTIONS_MIN = 4
SECTIONS_MAX = 8
TITLE_MIN = 8
DIGEST_MIN = 10

LIMITS = {
    "summary": (180, 480),
    "note": (12, 80),
    "claim_note": (10, 80),
    "term_note": (6, 60),
    "title_reason": (10, 60),
    "digest_reason": (10, 60),
    "section_text": (20, 4000),
}
CHECKS_LIMITS = {"count": (2, 4), "text": (15, 80)}
RISKS_LIMITS = {"count": (2, 3), "text": (20, 100)}

DEFAULT_BANNED_TERMS = ("最", "第一", "顶级", "绝对", "永久", "100%")
FORBIDDEN_PHRASES = (
    "包治百病",
    "稳赚不赔",
    "百分百有效",
    "绝对领先",
    "全网最低",
    "官方指定",
    "限时秒杀",
    "永久有效",
    "点击领取",
    "零风险",
)

TAG_PATTERNS = ("<script", "<iframe", "<link", "<style", "javascript:", "<object", "<embed")
EXTERNAL_PATTERNS = ('src="http', "src='http", 'href="http', "href='http", "url(http")

RULE_IDS = ("R-KEEP-01", "R-CLAIM-01", "R-TERM-01", "R-STYLE-01")
RULES = (
    {
        "code": "R-KEEP-01",
        "text": "排版只加结构与样式，正文按块原样保留，改字改数与漏段都会被门禁拦下",
        "blocking": True,
    },
    {
        "code": "R-CLAIM-01",
        "text": "稿件里带数字的句子逐条抽取，模型给出来源支撑/待补/冲突结论，数字不得改写",
        "blocking": True,
    },
    {
        "code": "R-TERM-01",
        "text": "极限词与敏感词逐处披露处理动作，标题与摘要不得出现，正文保留须标注原因",
        "blocking": False,
    },
    {
        "code": "R-STYLE-01",
        "text": "所见即所得：每个版块用行内样式，禁止脚本、外链样式与外部资源，保证可粘贴",
        "blocking": True,
    },
)

CHECK_IDS = (
    "G1-1",
    "G1-2",
    "G1-3",
    "G1-4",
    "G1-5",
    "G2-1",
    "G2-2",
    "G2-3",
    "G2-4",
    "G3-1",
    "G3-2",
    "G3-3",
    "G3-4",
    "G4-1",
    "G4-2",
    "G5-1",
    "G6-1",
    "G6-2",
    "G7-1",
    "G7-2",
)
CHECK_LABELS = {
    "G1-1": "summary 长度 180-480",
    "G1-2": "版块 4-8 个、字段集完整、kind 合法、section_id 唯一",
    "G1-3": "每节以 <section 开头、section 自带行内 style、文本 20 字以上",
    "G1-4": "每节 note 12-80 字",
    "G1-5": "HTML 无脚本、iframe、外链样式与外部资源",
    "G2-1": "block_ids 合法、全覆盖且顺序不乱",
    "G2-2": "每块正文在对应版块里逐字保留",
    "G2-3": "数字表述逐条有结论，claim_id 与程序一致",
    "G2-4": "敏感词逐处有处理动作与说明",
    "G3-1": "标题与摘要长度在限制内",
    "G3-2": "每条数字表述的数字都出现在成品 HTML",
    "G3-3": "summary 含字数、块数、版块数、核对条数与敏感词数",
    "G3-4": "标题与摘要不含极限词与承诺话术",
    "G4-1": "引用的 source_id 都真实存在",
    "G4-2": "支撑结论必须被来源原文覆盖，冲突与待补口径一致",
    "G5-1": "全文无营销承诺话术",
    "G6-1": "checks 2-4 条、risks 2-3 条且长度合规",
    "G6-2": "首节为导语，版块按原文块序排列",
    "G7-1": "模型文字里的数字都在白名单内",
    "G7-2": "成品正文与稿件正文逐字一致",
}
GATE_CHECKS = len(CHECK_IDS)

OUTPUT_KEYS = (
    "summary",
    "layout",
    "claims",
    "title",
    "digest",
    "terms",
    "checks",
    "risks",
)
SECTION_KEYS = ("section_id", "block_ids", "kind", "html", "note")
CLAIM_KEYS = ("claim_id", "verdict", "source_ids", "note")
TERM_KEYS = ("term", "action", "note")
TITLE_KEYS = ("text", "reason")
