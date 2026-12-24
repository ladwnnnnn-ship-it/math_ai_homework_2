from collections import defaultdict
from datetime import timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TOPICS = {
    "集合与逻辑": [],
    "代数运算": [],
    "方程与不等式": ["代数运算"],
    "函数定义域": ["方程与不等式"],
    "函数性质": ["函数定义域"],
    "求导": ["代数运算"],
    "导数与单调性": ["求导", "方程与不等式"],
    "极值与最值": ["导数与单调性"],
    "含参分类讨论": ["方程与不等式"],
    "三角函数": ["代数运算"],
    "向量": [],
    "数列": ["代数运算"],
    "立体几何": [],
    "解析几何": ["方程与不等式"],
    "圆锥曲线": ["解析几何"],
    "概率统计": [],
    "排列组合": [],
    "复数": [],
    "行列式": [],
    "矩阵运算": [],
    "矩阵的秩": ["矩阵运算"],
    "线性相关性": ["矩阵的秩"],
    "线性方程组": ["矩阵的秩"],
    "特征值与特征向量": ["行列式"],
    "相似矩阵": ["矩阵运算"],
    "二次型": ["矩阵运算"],
    "其他": [],
}
ERRORS = [
    "概念理解",
    "知识记忆",
    "审题理解",
    "数学建模",
    "解题策略",
    "运算执行",
    "逻辑推理",
    "数学表达",
    "检验反思",
    "待确认",
]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Step(Schema):
    criterion: str = Field(min_length=1)
    earned: float = Field(ge=0)
    possible: float = Field(gt=0)

    @model_validator(mode="after")
    def valid(self):
        if self.earned > self.possible:
            raise ValueError("步骤得分超过满分")
        return self


class Question(Schema):
    number: str = Field(min_length=1, max_length=50)
    problem: str
    work: str
    solution: str
    status: Literal["correct", "wrong", "unclear", "blank"]
    topic: str
    related: list[str] = []
    first_error: str = ""
    consequences: str = ""
    error_type: str = ""
    hypothesis: str = ""
    hint: str = ""
    check: str = ""
    rubric: list[Step] = []

    @model_validator(mode="after")
    def valid(self):
        if any(t not in TOPICS for t in [self.topic, *self.related]):
            raise ValueError("未知知识点")
        if self.status == "wrong":
            if (
                self.error_type not in ERRORS
                or not self.first_error
                or not self.hint
                or not self.check
            ):
                raise ValueError("错题需要首错证据、类型、提示、复测题")
        elif (
            self.error_type or self.first_error or self.consequences or self.hypothesis
        ):
            raise ValueError("只对错题记录错因")
        if self.status in ("correct", "wrong") and not all(
            [self.problem, self.work, self.solution]
        ):
            raise ValueError("缺少题目、作答或解答")
        if self.status in ("unclear", "blank") and self.rubric:
            raise ValueError("无法判断的题不计分")
        return self


class Report(Schema):
    title: str = Field(min_length=1, max_length=80)
    questions: list[Question] = Field(min_length=1, max_length=150)

    @model_validator(mode="after")
    def unique(self):
        if len({q.number for q in self.questions}) != len(self.questions):
            raise ValueError("题号重复，请用页码或小问区分")
        return self


def score(report):
    steps = [s for q in report.questions for s in q.rubric]
    return (
        dict(
            earned=sum(s.earned for s in steps),
            possible=sum(s.possible for s in steps),
            scored_questions=sum(bool(q.rubric) for q in report.questions),
        )
        if steps
        else None
    )


def summarize(rows, today):
    groups, errors = defaultdict(list), defaultdict(list)
    excluded = defaultdict(int)
    for r in rows:
        for q in r["report"]["questions"]:
            if (
                not r["confirmed"]
                or q["status"] in ("unclear", "blank")
                or r["mode"] == "unknown"
            ):
                excluded[
                    "draft"
                    if not r["confirmed"]
                    else q["status"]
                    if q["status"] in ("unclear", "blank")
                    else "unknown"
                ] += 1
                continue
            event = dict(
                id=r["id"],
                number=q["number"],
                day=r["day"],
                mode=r["mode"],
                correct=q["status"] == "correct",
            )
            groups[q["topic"]].append(event)
            if not event["correct"] and r["mode"] in ("independent", "retest"):
                errors[q["topic"], q["error_type"]].append(
                    dict(
                        **event,
                        evidence=q["first_error"],
                        hint=q["hint"],
                        check=q["check"],
                    )
                )
    topics, plan = [], []
    for topic, events in groups.items():
        solo = [e for e in events if e["mode"] in ("independent", "retest")]
        n = len(solo)
        hits = sum(e["correct"] for e in solo)
        days = {e["day"] for e in solo if not e["correct"]}
        state = "证据不足"
        if solo and not solo[-1]["correct"]:
            state = (
                "需要复习"
                if any(e["correct"] for e in solo[:-1])
                else ("存在困难" if len(days) >= 2 else "待验证")
            )
        elif solo:
            state = "初步掌握"
            if (
                n >= 3
                and all(e["correct"] for e in solo[-3:])
                and (solo[-1]["day"] - solo[-3]["day"]).days >= 7
                and solo[-1]["mode"] == "retest"
            ):
                state = "稳定掌握"
        elif any(e["correct"] for e in events):
            state = "正在学习"
        counts = {}
        for mode in ["independent", "retest", "assisted", "correction"]:
            subset = [e for e in events if e["mode"] == mode]
            counts[mode] = [sum(e["correct"] for e in subset), len(subset)]
        topics.append(
            dict(
                topic=topic,
                state=state,
                hits=hits,
                total=n,
                counts=counts,
                error_days=len(days),
                evidence=events,
            )
        )
        if days and state != "稳定掌握":
            last = next(e for e in reversed(solo) if not e["correct"])
            issue = next(
                v
                for (t, _), vs in errors.items()
                if t == topic
                for v in reversed(vs)
                if v["id"] == last["id"] and v["number"] == last["number"]
            )
            due = solo[-1]["day"] + timedelta(days=7 if solo[-1]["correct"] else 2)
            plan.append(
                dict(
                    topic=topic,
                    error_days=len(days),
                    prerequisites=TOPICS[topic],
                    due=due,
                    overdue=due < today,
                    source=issue,
                    action="另出同知识点变式，独立复测"
                    if solo[-1]["correct"]
                    else "先追问首错步骤，再独立完成复测题",
                )
            )
    plan.sort(key=lambda p: (-p["error_days"], p["due"]))
    hits = sum(t["hits"] for t in topics)
    total = sum(t["total"] for t in topics)
    summary = [
        f"范围内共 {len(rows)} 份记录，独立作答与独立复测共 {total} 题，答对 {hits} 题。"
        if total
        else "当前范围内没有已确认的独立作答或复测，暂不判断掌握情况。"
    ]
    for item in plan[:3]:
        src = item["source"]
        summary.append(
            f"{item['topic']}在 {item['error_days']} 个作业日出现错误。"
            f"最近一次见 {src['day']} 的{src['number']}。{item['action']}。"
        )
    return dict(
        records=len(rows),
        excluded=dict(excluded),
        topics=topics,
        plan=plan,
        summary=summary,
        hits=hits,
        total=total,
        errors=[
            dict(topic=t, error_type=k, count=len(v), evidence=v)
            for (t, k), v in sorted(errors.items(), key=lambda x: -len(x[1]))
        ],
    )
