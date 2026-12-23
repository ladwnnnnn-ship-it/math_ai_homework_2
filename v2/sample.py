"""Load synthetic records only into a local demo database."""

import os
from datetime import timedelta
from uuid import uuid4

from main import Save, Student, create, demo, save, students, today


def example(i=0):
    n = i + 2
    right = i >= 2
    q = dict(
        number="第 3 题",
        problem=f"解不等式 -{n}x > {2 * n}",
        work="x < -2" if right else "x > -2",
        solution=f"两边除以 -{n}，不等号反向，得到 x < -2。",
        topic="方程与不等式",
        related=["代数运算"],
        status="correct" if right else "wrong",
        rubric=[
            dict(criterion="不等式方向与解集", earned=2 if right else 0, possible=2)
        ],
    )
    if not right:
        q.update(
            first_error="写成 x > -2，除以负数后方向未改变",
            error_type="运算执行",
            hypothesis="可能没有检查除数的符号，需追问验证。",
            hint="取 x=0 代回原式和你的答案，判断一致吗？",
            check=f"解不等式 -{n + 3}x < {n + 3}，并用一个数检验。",
        )
    return dict(title=f"不等式练习 {i + 1}", questions=[q])


if __name__ == "__main__":
    if not demo() or os.getenv("MATH_DB"):
        raise SystemExit("Set MATH_DEMO=1 and unset MATH_DB first")
    owner = "local-demo"
    if students(owner):
        raise SystemExit("Demo already contains students")
    sid = create(Student(name="小林（示例）"), owner)["id"]
    for i, mode in enumerate(["independent", "independent", "correction", "retest"]):
        save(
            sid,
            uuid4(),
            Save(
                report=example(i),
                day=today() - timedelta(days=12 - i * 3),
                confirmed=True,
                mode=mode,
            ),
            owner,
        )
