import hashlib
import json
import os
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import httpx
import psycopg
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field

import coach
import materials
import provider
from learning import ERRORS, TOPICS, Report, Schema, score, summarize
from storage import db

app = FastAPI(title="数学学情分析", version="2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")],
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type"],
)
security = HTTPBearer()
TZ = timezone(timedelta(hours=8))


@app.exception_handler(RequestValidationError)
async def validation_failure(request, exc):
    if request.url.path in ("/auth/session", "/auth/register"):
        return JSONResponse(
            {"detail": "请检查邮箱、密码和必填信息，注册密码至少 8 位"}, status_code=422
        )
    return await request_validation_exception_handler(request, exc)


def today():
    return datetime.now(TZ).date()


def demo():
    return os.getenv("MATH_DEMO") == "1" and not os.getenv("RENDER")


def headers(token):
    return {
        "apikey": os.environ["SUPABASE_ANON_KEY"],
        "Authorization": "Bearer " + token,
    }


def account(auth: HTTPAuthorizationCredentials = Depends(security)):
    if demo():
        if auth.credentials == "demo":
            return {"id": "local-demo"}
        raise HTTPException(401, "演示令牌错误")
    try:
        r = httpx.get(
            os.environ["SUPABASE_URL"].rstrip("/") + "/auth/v1/user",
            headers=headers(auth.credentials),
            timeout=10,
        )
        if r.status_code in (401, 403):
            raise HTTPException(401, "登录已过期")
        user = r.raise_for_status().json()
        user["id"] = str(UUID(user["id"]))
        return user
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        raise HTTPException(503, "认证服务不可用") from None


def identity(user=Depends(account)):
    if not demo() and user["id"] not in teacher_ids():
        raise HTTPException(403, "当前账号没有教师权限")
    return user["id"]


def charge(owner):
    if demo():
        raise HTTPException(403, "演示环境禁用外部服务")
    if not all(
        os.getenv(k) for k in ["THIRD_API_KEY", "THIRD_BASE_URL", "THIRD_MODEL"]
    ):
        raise HTTPException(503, "模型未配置")
    with db() as c:
        changed = c.execute(
            """INSERT INTO usage VALUES(?,?,1)
            ON CONFLICT(owner,day) DO UPDATE SET n=usage.n+1 WHERE usage.n<?""",
            (owner, today().isoformat(), int(os.getenv("DAILY_LIMIT", "20"))),
        ).rowcount
        if not changed:
            raise HTTPException(429, "今日调用次数已用完")


class Student(Schema):
    name: str = Field(min_length=1, max_length=50)


class Save(Schema):
    day: date
    mode: Literal["unknown", "independent", "assisted", "correction", "retest"]
    confirmed: bool = False
    version: int = Field(default=0, ge=0)
    report: Report


def check(c, owner, sid):
    if not c.execute(
        "SELECT 1 FROM students WHERE owner=? AND id=?", (owner, str(sid))
    ).fetchone():
        raise HTTPException(404, "学生不存在")


@app.get("/meta")
def meta(owner=Depends(identity)):
    return dict(
        topics=TOPICS,
        errors=ERRORS,
        demo=demo(),
        today=today(),
        admin=not demo() and owner in os.getenv("ADMIN_IDS", "").split(","),
    )


@app.post("/students")
def create(data: Student, owner=Depends(identity)):
    sid = str(uuid4())
    with db() as c:
        c.execute("INSERT INTO students VALUES(?,?,?)", (owner, sid, data.name))
    return dict(id=sid, name=data.name)


@app.get("/students")
def students(owner=Depends(identity)):
    with db() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT id,name FROM students WHERE owner=? ORDER BY name,id", (owner,)
            )
        ]


@app.post("/grade", response_model=Report)
def grade(
    files: list[UploadFile] = File(...),
    owner=Depends(identity),
    roles: list[str] | None = Form(None),
):
    parts = materials.images(files, roles)
    charge(owner)
    return provider.ask("请逐题批改这份作业", parts)


@app.post("/admin/chat")
def chat(
    message: str = Form(..., min_length=1, max_length=12000),
    files: list[UploadFile] | None = File(None),
    owner=Depends(identity),
):
    if not meta(owner)["admin"]:
        raise HTTPException(403, "仅管理员可用")
    parts = materials.images(files or [])
    charge(owner)
    return dict(reply=provider.ask(message, parts, False))


@app.put("/students/{sid}/records/{rid}")
def save(sid: UUID, rid: UUID, data: Save, owner=Depends(identity)):
    if data.day > today():
        raise HTTPException(422, "作业日期不能在未来")
    args = (
        data.day.isoformat(),
        data.mode,
        int(data.confirmed),
        data.report.model_dump_json(),
        owner,
        str(sid),
        str(rid),
    )
    with db() as c:
        check(c, owner, sid)
        if data.version == 0:
            ok = c.execute(
                """INSERT INTO records(day,mode,confirmed,body,owner,student,id,version,created)
                          VALUES(?,?,?,?,?,?,?,1,?) ON CONFLICT(id) DO NOTHING""",
                (*args, datetime.now(TZ).isoformat()),
            ).rowcount
        else:
            ok = c.execute(
                """UPDATE records SET day=?,mode=?,confirmed=?,body=?,version=version+1
                            WHERE owner=? AND student=? AND id=? AND version=?""",
                (*args, data.version),
            ).rowcount
        if not ok:
            raise HTTPException(409, "记录已更新，请重新读取")
    return dict(id=str(rid), version=data.version + 1, score=score(data.report))


def unpack(r):
    data = dict(r)
    data.pop("owner")
    data["day"] = date.fromisoformat(data["day"])
    data["confirmed"] = bool(data["confirmed"])
    report = Report.model_validate_json(data.pop("body"))
    return dict(**data, report=report.model_dump(), score=score(report))


@app.get("/students/{sid}/records/{rid}")
def detail(sid: UUID, rid: UUID, owner=Depends(identity)):
    with db() as c:
        r = c.execute(
            "SELECT * FROM records WHERE owner=? AND student=? AND id=?",
            (owner, str(sid), str(rid)),
        ).fetchone()
        if not r:
            raise HTTPException(404, "找不到记录")
        return unpack(r)


def scope(
    sid: UUID, start: date = date.min, end: date = date.max, owner=Depends(identity)
):
    if start > end:
        raise HTTPException(422, "开始时间晚于结束时间")
    with db() as c:
        check(c, owner, sid)
    return (owner, str(sid), start.isoformat(), end.isoformat())


WHERE = " FROM records WHERE owner=? AND student=? AND day BETWEEN ? AND ? "


@app.get("/students/{sid}/records")
def history(
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    args=Depends(scope),
):
    with db() as c:
        total = c.execute("SELECT count(*) AS total" + WHERE, args).fetchone()["total"]
        title_sql = "body::jsonb->>'title'" if c.pg else "json_extract(body,'$.title')"
        items = c.execute(
            "SELECT id,day,mode,confirmed,version,"
            + title_sql
            + " AS title"
            + WHERE
            + "ORDER BY day DESC,created DESC LIMIT ? OFFSET ?",
            (*args, limit, offset),
        )
        return dict(
            total=total,
            items=[dict(dict(r), confirmed=bool(r["confirmed"])) for r in items],
        )


@app.get("/students/{sid}/analysis")
def analysis(ids: list[UUID] | None = Query(None), args=Depends(scope)):
    selected = {str(i) for i in ids or []}
    with db() as c:
        rows = [
            unpack(r)
            for r in c.execute("SELECT *" + WHERE + "ORDER BY day,created", args)
            if not selected or r["id"] in selected
        ]
    if selected and len(rows) != len(selected):
        raise HTTPException(422, "部分记录不属于当前范围")
    return summarize(rows, today())


@app.get("/students/{sid}/records/{rid}/download", response_class=PlainTextResponse)
def download(sid: UUID, rid: UUID, owner=Depends(identity)):
    record = detail(sid, rid, owner)
    report = record["report"]
    lines = [
        "# " + report["title"],
        str(record["day"]),
        "教师已确认" if record["confirmed"] else "待复核",
    ]
    for q in report["questions"]:
        lines.extend(
            [
                "## " + q["number"] + " · " + q["topic"],
                q["status"],
                q["problem"],
                "学生作答：" + q["work"],
            ]
        )
        for key, label in [
            ("first_error", "首错"),
            ("consequences", "连带影响"),
            ("hypothesis", "待验证假设"),
            ("hint", "追问"),
            ("solution", "解析"),
            ("check", "复测题"),
        ]:
            if q[key]:
                lines.append(label + "：" + q[key])
        for step in q["rubric"]:
            lines.append(f"- {step['criterion']} {step['earned']}/{step['possible']}")
    return PlainTextResponse(
        "\n\n".join(lines),
        headers={"Content-Disposition": f'attachment; filename="{rid}.md"'},
    )


@app.post("/students/{sid}/coaching")
def coaching(ids: list[UUID] | None = Query(None), args=Depends(scope)):
    stats = analysis(ids, args)
    if not stats["total"]:
        raise HTTPException(422, "暂无独立作答数据")
    facts = dict(
        total=stats["total"],
        hits=stats["hits"],
        topics=[
            {k: v for k, v in t.items() if k != "evidence"} for t in stats["topics"]
        ],
        errors=[
            {k: v for k, v in e.items() if k != "evidence"} for e in stats["errors"]
        ],
        priorities=[
            dict(topic=p["topic"], action=p["action"], prerequisites=p["prerequisites"])
            for p in stats["plan"]
        ],
    )
    charge(args[0])
    reply = provider.ask(
        "根据以下完整分组统计，为家教写下节课简报。counts 为各模式[正确数,总数]。"
        "区分观察和假设，样本少时说明局限。最多选三个重点，各给追问、活动和独立复测标准。"
        "不能臆测学生心理、具体题目和成绩趋势。"
        + json.dumps(facts, ensure_ascii=False),
        [],
        False,
    )
    return dict(reply=reply)


@app.get("/legacy")
def legacy(
    offset: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=50),
    auth: HTTPAuthorizationCredentials = Depends(security),
    user=Depends(account),
):
    owner = user["id"]
    if demo():
        raise HTTPException(403, "演示环境禁用外部服务")
    try:
        r = httpx.get(
            os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1/analyses",
            headers=headers(auth.credentials),
            params=dict(
                select="id,title,timestamp,result_text",
                user_id="eq." + owner,
                order="timestamp.desc,id.desc",
                limit=limit,
                offset=offset,
            ),
        )
        return r.raise_for_status().json()
    except (ValueError, httpx.HTTPError):
        raise HTTPException(502, "旧记录读取失败，请检查原表和读取权限") from None


@app.get("/student", include_in_schema=False)
def portal():
    return FileResponse(
        Path(__file__).with_name("student.html"), headers={"Cache-Control": "no-store"}
    )


@app.post("/students/{sid}/access")
def issue_access(sid: UUID, revoke: bool = False, owner=Depends(identity)):
    with db() as c:
        check(c, owner, sid)
        c.execute("DELETE FROM learner_tokens WHERE student=?", (str(sid),))
        if revoke:
            return {"revoked": True}
        token = secrets.token_urlsafe(32)
        expires = datetime.now(TZ) + timedelta(days=7)
        c.execute(
            "INSERT INTO learner_tokens VALUES(?,?,?) ON CONFLICT(student) DO UPDATE SET digest=excluded.digest,expires=excluded.expires",
            (str(sid), hashlib.sha256(token.encode()).hexdigest(), expires.isoformat()),
        )
        return dict(token=token, expires=expires)


def learner(auth: HTTPAuthorizationCredentials = Depends(security)):
    if auth.credentials.count(".") == 2 and not demo():
        user = account(auth)
        uid = user["id"]
        owners = teacher_ids()
        if uid in owners or len(owners) != 1:
            raise HTTPException(403, "请使用学生账号登录")
        owner = next(iter(owners))
        name = (
            str(
                (user.get("user_metadata") or {}).get("name")
                or user.get("email", "").split("@")[0]
            ).strip()[:50]
            or "学生"
        )
        with db() as c:
            c.execute(
                "INSERT INTO students(owner,id,name) VALUES(?,?,?) ON CONFLICT(id) DO NOTHING",
                (owner, uid, name),
            )
            row = c.execute(
                "SELECT owner,id,name FROM students WHERE owner=? AND id=?",
                (owner, uid),
            ).fetchone()
            if not row:
                raise HTTPException(403, "档案归属不匹配")
            return dict(row)
    digest = hashlib.sha256(auth.credentials.encode()).hexdigest()
    with db() as c:
        r = c.execute(
            """SELECT owner,id,name FROM students JOIN learner_tokens ON student=id
                       WHERE digest=? AND expires>?""",
            (digest, datetime.now(TZ).isoformat()),
        ).fetchone()
        if not r:
            raise HTTPException(401, "学生访问码无效或已过期")
        return dict(r)


@app.post("/learner/coach")
def student_coach(data: coach.Query, user=Depends(learner)):
    charge("coach:" + user["id"])
    return coach.answer(user, data)


@app.get("/learner/analytics")
def analytics(user=Depends(learner)):
    rows = []
    with db() as c:
        for row in c.execute(
            """SELECT * FROM records WHERE owner=? AND student=? AND confirmed=1
                  AND mode IN ('independent','retest') ORDER BY day DESC,created DESC""",
            (user["owner"], user["id"]),
        ):
            r = unpack(row)
            topics = {}
            for q in r["report"]["questions"]:
                if q["status"] in ("wrong", "correct"):
                    counts = topics.setdefault(q["topic"], [0, 0])
                    counts[0] += int(q["status"] == "wrong")
                    counts[1] += 1
            if not topics:
                continue
            s = r["score"]
            points = None
            if s and s["scored_questions"] == len(r["report"]["questions"]):
                points = 100 * s["earned"] / s["possible"]
            rows.append(dict(day=r["day"], topics=topics, points=points))
            if len(rows) == 10:
                break
    return dict(name=user["name"], rows=rows[::-1], demo=demo())


@app.post("/learner/submit")
def submit(
    files: list[UploadFile] = File(...),
    mode: Literal["independent", "assisted", "unknown"] = Form("unknown"),
    user=Depends(learner),
    roles: list[str] | None = Form(None),
):
    report = grade(files, user["owner"], roles)
    try:
        saved = save(
            UUID(user["id"]),
            uuid4(),
            Save(day=today(), mode=mode, confirmed=False, report=report),
            user["owner"],
        )
    except (sqlite3.Error, psycopg.Error, RuntimeError):
        return dict(saved=False, report=report)
    return dict(saved=True, id=saved["id"], report=report)


def teacher_ids():
    return {s.strip() for s in os.getenv("TEACHER_IDS", "").split(",") if s.strip()}


@app.get("/", include_in_schema=False)
@app.get("/teacher", include_in_schema=False)
def teacher_page():
    return FileResponse(
        Path(__file__).with_name("teacher.html"), headers={"Cache-Control": "no-store"}
    )


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def readiness():
    from fastapi.responses import JSONResponse

    configured = all(
        os.getenv(k) for k in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "TEACHER_IDS")
    )
    model = all(
        os.getenv(k) for k in ("THIRD_MODEL", "THIRD_API_KEY", "THIRD_BASE_URL")
    )
    try:
        with db() as c:
            for table in ("students", "records", "learner_tokens", "usage"):
                c.execute("SELECT 1 FROM " + table + " LIMIT 0")
        database = True
    except (RuntimeError, psycopg.Error, sqlite3.Error):
        database = False
    return JSONResponse(
        dict(database=database, auth_configured=configured, model_configured=model),
        status_code=200 if database and configured and model else 503,
    )


@app.get("/teacher.js", include_in_schema=False)
def script():
    return FileResponse(
        Path(__file__).with_name("teacher.js"), media_type="text/javascript"
    )


@app.get("/auth/config")
def config():
    return {"demo": demo()}


def session_result(tokens):
    uid = str(UUID(tokens["user"]["id"]))
    role = "teacher" if uid in teacher_ids() else "student"
    return dict(
        role=role,
        **{k: tokens[k] for k in ("access_token", "refresh_token", "expires_in")},
    )


def admin_issuer(owner=Depends(identity)):
    if demo() or owner not in os.getenv("ADMIN_IDS", "").split(","):
        raise HTTPException(403, "仅管理员可管理邀请码")
    return owner


@app.post("/invites")
def invite(owner=Depends(admin_issuer)):
    code = secrets.token_hex(10).upper()
    digest = hashlib.sha256(code.encode()).hexdigest()
    expires = (datetime.now(TZ) + timedelta(days=7)).isoformat()
    with db() as c:
        c.execute(
            "DELETE FROM invites WHERE expires<=?", (datetime.now(TZ).isoformat(),)
        )
        c.execute(
            "INSERT INTO invites(digest,issuer,expires) VALUES(?,?,?)",
            (digest, owner, expires),
        )
    return dict(code=code, expires=expires, id=digest)


@app.get("/invites")
def invites(owner=Depends(admin_issuer)):
    with db() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT digest AS id,expires FROM invites WHERE issuer=? AND expires>? ORDER BY expires DESC",
                (owner, datetime.now(TZ).isoformat()),
            )
        ]


@app.delete("/invites/{digest}")
def revoke(digest: str, owner=Depends(admin_issuer)):
    with db() as c:
        c.execute("DELETE FROM invites WHERE digest=? AND issuer=?", (digest, owner))
    return {"ok": True}


class Signup(Schema):
    model_config = dict(str_strip_whitespace=False)
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+[.][^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=50)


@app.post("/auth/register")
def register(data: Signup):
    if demo():
        raise HTTPException(403, "演示模式不支持注册")
    code = data.code.strip().upper()
    digest = hashlib.sha256(code.encode()).hexdigest()
    with db() as c:
        if not c.execute(
            "SELECT 1 FROM invites WHERE digest=? AND expires>?",
            (digest, datetime.now(TZ).isoformat()),
        ).fetchone():
            raise HTTPException(400, "邀请码错误、已使用或已过期")
    try:
        r = httpx.post(
            os.environ["SUPABASE_URL"].rstrip("/") + "/auth/v1/signup",
            headers={"apikey": os.environ["SUPABASE_ANON_KEY"]},
            json=dict(
                email=data.email,
                password=data.password,
                data=dict(yuanshu_invite=code, name=data.name),
            ),
            timeout=20,
        )
        if r.status_code == 429:
            raise HTTPException(429, "注册过于频繁，请稍后重试")
        if r.status_code in (400, 422):
            raise HTTPException(400, "邮箱可能已注册或密码不符合要求，请检查后再试")
        result = r.raise_for_status().json()
        if "access_token" not in result:
            return {"confirm": True}
        return session_result(result)
    except (KeyError, ValueError, httpx.HTTPError, TypeError):
        raise HTTPException(503, "注册未确认，请尝试登录或检查邀请码") from None


class Login(Schema):
    model_config = dict(str_strip_whitespace=False)
    email: str = ""
    password: str = ""
    refresh_token: str = ""


@app.post("/auth/session")
def login(data: Login):
    if demo():
        raise HTTPException(403, "演示环境不接受密码")
    refresh = bool(data.refresh_token)
    grant = "refresh_token" if refresh else "password"
    body = (
        {"refresh_token": data.refresh_token}
        if refresh
        else {"email": data.email.strip(), "password": data.password}
    )
    try:
        res = httpx.post(
            os.environ["SUPABASE_URL"].rstrip("/") + "/auth/v1/token",
            params={"grant_type": grant},
            headers={"apikey": os.environ["SUPABASE_ANON_KEY"]},
            json=body,
            timeout=15,
        )
        if res.status_code == 429:
            raise HTTPException(429, "登录过于频繁，请稍后再试")
        if res.status_code in (400, 401, 403) and "email_not_confirmed" in res.text:
            raise HTTPException(401, "请先完成原账号的邮箱验证")
        if res.status_code in (400, 401, 403):
            raise HTTPException(401, "邮箱或密码错误，或登录已过期")
        tokens = res.raise_for_status().json()
        return session_result(tokens)
    except (KeyError, ValueError, httpx.HTTPError, TypeError):
        raise HTTPException(503, "请检查 Supabase 配置和服务状态") from None


@app.post("/auth/logout")
def logout(auth: HTTPAuthorizationCredentials = Depends(security)):
    if not demo():
        try:
            httpx.post(
                os.environ["SUPABASE_URL"].rstrip("/") + "/auth/v1/logout?scope=local",
                headers=headers(auth.credentials),
                timeout=8,
            ).raise_for_status()
        except (KeyError, httpx.HTTPError):
            raise HTTPException(503, "已清理本地会话，远程注销未确认") from None
    return {"ok": True}


@app.middleware("http")
async def private_responses(request, call_next):
    result = await call_next(request)
    result.headers["Cache-Control"] = "no-store"
    result.headers["Referrer-Policy"] = "no-referrer"
    return result
