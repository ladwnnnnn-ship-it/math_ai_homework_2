# 源数 · 教师与学生端

同一个 FastAPI 服务提供教师工作台 `/`、学生入口 `/student` 和 API。仓库根目录的旧 Streamlit 应用独立运行。

## Render

1. 在 Supabase Authentication → Users 查看教师的 UUID。数据库 SQL Editor 执行一次 schema.sql（已创建 yuanshu 四表的项目无需重复）。如通过命令初始化，在 v2 内设置 DATABASE_URL 后运行 python storage.py。迁移只创建独立 schema，不修改 public.analyses。旧报告按原账号权限在「旧版报告」只读显示。
2. 连接 GitHub 的 main，创建 Python Web Service，Root Directory 填 v2，Build Command 填 `pip install -r requirements.txt`，Start Command 填 `uvicorn main:app --host 0.0.0.0 --port $PORT`，Health Check Path 填 /health。生产环境不要开启 MATH_DEMO 或 MATH_TEST_SQLITE。
3. 在 Environment 设置下表中的变量，保存后部署。切勿提交 .env 或截图分享密钥。访问 /ready，三个字段应为 true。此检查验证表可读和配置是否齐全，登录和模型需分别实测。

| 变量 | 来源 |
|---|---|
| DATABASE_URL | Supabase 项目 Connect → Session pooler，选 URI，端口 5432，替换 [YOUR-PASSWORD]，特殊字符需 URL 编码。用户名通常为 postgres.项目ID。仅服务端使用，优先使用有必要读写权限的专用数据库用户 |
| SUPABASE_URL | 原项目 https 地址 |
| SUPABASE_ANON_KEY | 项目的 publishable 或 legacy anon key，不填 service_role |
| TEACHER_IDS | 单一教师 UUID，邮箱学生档案归该教师管理 |
| ADMIN_IDS | 可生成邀请码和使用助教的教师 UUID |
| THIRD_BASE_URL | OpenAI 兼容接口根地址，仅填域名时默认使用 /v1/chat/completions，也可填写带版本的根地址或完整的 /chat/completions 地址 |
| THIRD_API_KEY | 模型服务密钥 |
| THIRD_MODEL | 支持图像和文本的模型名 |
| DAILY_LIMIT | 每位教师与其学生共享的每日请求上限，默认 20 |
| PYTHON_VERSION | 使用 3.12 系列 |

也可分开填写连接信息。设置 SUPABASE_POOLER_HOST 为 Connect 里 Session pooler 的主机名（不含协议、端口或路径），DATABASE_URL 就可以只填原始数据库密码，不加引号、不做 URL 编码。应用通过 SUPABASE_URL 取得项目标识并使用 5432 端口。完整 URI 仍然优先。

## 使用

- 初始化 schema.sql 后，在 Supabase SQL Editor 依次执行一次 invite.sql 和 strip_invite.sql。该迁移限制整个项目的 auth.users 新增，包括旧客户端和后台创建。已注册账号保留。迁移之前请确认该项目仅供本应用使用。
- 首页和 /student 都可使用邮箱密码。原账号不需要邀请码。教师在「学生档案」生成、复制或撤销邀请码，学生在 /student#register 注册。每码使用一次，七天过期。数据库仅保存邀请码摘要，注册事务失败时不会消耗邀请码。
- 学生首次邮箱登录按账号 ID 独立建档，「我的」可查看本人的旧版报告。原手建档案仍可通过学生访问码登录，系统不会按同名自动合并，不向访问码开放旧报告。跨入口跳转临时使用 sessionStorage 传递登录信息，读取后立即删除。
- 教师和学生都可上传多份 PDF、JPG 和 PNG，按顺序添加或混传。每次选择同一学生同一份作业，可标注试卷、答题卡或自动识别，按题号联合批改。每次至多 9 个文件、20 页，图片每张最多 8 MiB，PDF 每份最多 24 MiB，总计 32 MiB，转成 JPEG 后总计最多 18 MiB。请先解除 PDF 密码保护。提交前可排序并标明作答方式，提交后先保存为待复核记录。图片和 PDF 渲染页会发往配置的模型供应商，请遮挡姓名等信息并取得适当授权。数据库只保存结构化报告，不保存原图，教师若需核对请保留原卷。
- 教师在作业记录刷新，打开待复核记录，检查题干、过程、评分、作答方式和错因，确认后保存。编辑发生冲突时先重新读取。下载取最近保存版本。学生端「我的」刷新分析。教师可在概览生成备课简报，分析、错题与复测支持按时段查看。
- 学生独立练习统计只纳入教师确认的独立完成与独立复测。只有完整评分才折算百分制，草稿、模糊题和空白题不影响正确率。知识点状态是启发式规则，仍需教师判断。
- 如服务使用免费实例，闲置后首次访问可能需要等待。上线前请用无个人信息的练习逐步验收。请为数据库做好备份，限制第三方模型消费。

## 本地测试

在 v2 目录执行。演示模式只绑定本机，使用独立 SQLite，禁用外部模型。学生端直接打开 HTML 为离线示例，在线可使用邮箱或学生访问码。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
$env:MATH_DEMO="1"
.\.venv\Scripts\python.exe sample.py
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

## 学生助教与失分分析

在「分析」点「生成分析图表」，或在「问 AI」发消息。支持接着上次的回答指定范围、分类与图形，如“只看最近三次，用饼图表示疑似粗心占比，再按知识点画条形图”。点击分类可核对题号。新对话、退出或刷新可清除本页对话。

- 默认只读本人已确认的独立练习和复测。选择全部时包含待复核、提示、订正等记录。最近 1 至 10 份作业，最多选取 60 道判定对错的题，按时间倒序，空白和待辨认不参与。旧版纯文本报告不计入。
- 问题和最近 6 轮对话摘要、题目与作答等必要摘录会提交给配置的模型。对话只放在页面内存中，不写入应用数据库。每名学生每天单独使用 DAILY_LIMIT 次助教调用，与批改分开计数。
- 模型选择图表维度，可以提出自定义分组。服务器根据题目 ID 去重并计算数值，证据不足或分组冲突时归入未分类。推测不能用作正式成绩。评分不全时显示错题数，实际扣分按各步骤满分减实得分累计。
