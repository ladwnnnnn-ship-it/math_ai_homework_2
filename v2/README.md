# 数学作业分析 API v2

独立 Python 3.12 服务，含源数学生端。原 Streamlit 应用继续按旧配置运行。教师通过 Supabase 登录，学生只获得限定到本人档案的访问码。请先用合成数据体验。

## 源数学生端

1. 双击 student.html 可离线查看示例图表、选图与排序。要提交，请启动下方服务，在浏览器访问同源 /student。手机使用相机时建议通过 HTTPS 访问，实际拍照入口取决于浏览器与设备。
2. 教师在 /docs 完成 Authorize，GET /students 获取档案 id，POST /students/{sid}/access 签发七天有效的个人访问码。只将该响应里的 token 私下交给对应学生。重新签发会使旧码失效，传 revoke=true 可撤销。持码人可查看此学生统计并消耗该教师的批改额度，请勿公开访问码。
3. 学生在「我的」输入访问码，连接后首页使用 /learner/analytics 的数据，切换最近 3、5、10 次。访问码只存于当前网页内存。教师复核后，学生可在「我的」刷新分析。退出或刷新页面后需重新连接，未连接时仅显示示例。演示服务不调用外部模型。
4. 「拍照上传」对接 /learner/submit，选择作答方式并提交，模型返回的逐题结果保存为草稿，暂时不会影响统计。教师使用原有 records 接口查看及确认。未标记、辅助作答、未确认的记录不计入独立练习。模糊与空白题不进入错误率。完整评分按百分制分段，60–69 指大于等于 60 且小于 70，其余类推。强化建议先按错题数，再按错误率排序。

## 本地体验（Windows PowerShell，从仓库根目录执行）

```powershell
cd v2
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
$env:MATH_DEMO="1"
.\.venv\Scripts\python.exe sample.py
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

打开 http://127.0.0.1:8000/docs ，点 Authorize，输入 demo。先查 GET /students，再把 id 填到 GET /students/{sid}/analysis。示例档案仅在空库初始化一次。此模式使用 demo.sqlite3、固定令牌和虚构作业，禁止外部调用，勿对外开放。模拟批改时可用 fixtures.json 的 grade 字段。export_contract.py 使用临时库重新生成样例和 OpenAPI 文档，运行会改变样例 UUID 和日期。

## 真实环境

关闭演示进程，在新终端设置进程环境变量后从 v2 重新启动 uvicorn。不会读取旧的 Streamlit secrets，也不会自动读取 .env。

| 变量 | 用法 |
|---|---|
| MATH_DEMO | 关闭时设为 0 或不设 |
| SUPABASE_URL、SUPABASE_ANON_KEY | 原项目 URL 和公开 anon key，服务端向 Auth 验证每次请求的用户令牌 |
| THIRD_BASE_URL、THIRD_API_KEY、THIRD_MODEL | OpenAI 兼容的视觉模型根路径（如以 /v1 结尾）、服务端密钥和模型名，需支持 chat/completions、图文输入和 16000 输出上限 |
| ADMIN_IDS | 可选，逗号分隔的 Supabase 用户 UUID，无空格 |
| DAILY_LIMIT | 每账号每日请求次数，默认 20，正整数。批改、教学简报、管理对话共享，发出后失败也计次 |
| FRONTEND_ORIGIN | 唯一允许的跨域前端源，默认 http://localhost:5173 |
| MATH_DB | SQLite 文件路径，默认 math.sqlite3。部署时必须指定持久卷上的绝对路径并备份，不能放在临时容器文件系统 |

前端由 Supabase 客户端负责注册、登录、刷新和注销。请求使用 Authorization: Bearer <access_token>。无 service_role。旧 analyses 表需要为登录者配置本人行的 SELECT 权限和 RLS。GET /legacy 只读旧报告，不迁移或推测历史错因。新档案只保存在此服务的 SQLite 中。不要混用演示和正式库。

部署前在网关限制请求体（建议 26 MiB）、并发和总费用。应用解析 multipart 后校验实际格式、张数、字节与像素。使用 HTTPS，保护数据库和备份，关闭请求正文日志。照片会发给配置的第三方模型，应用不把原图存入数据库，但题目和作答文字会持久化。使用真实学生数据前先核实第三方留存政策和授权，遮盖姓名等信息。没有内建自动清理。多实例或无持久盘的部署应先更换数据库。

## 教学口径

一份记录共用一种作答模式，混合模式请拆开保存。每题仅统计一个主技能，关联技能和连带错误不重复计错。主技能和错因来自可编辑的有限词表。分数只累加有评分依据的步骤，部分评分不能当整卷总分。模型结果必须由教师核对原图，尤其检查漏题、错读、难度差异和合法替代解法。复测题也须复核。

日期按 UTC+8 自然日，区间含两端。同日按首次保存顺序。统计只取选中范围，草稿、未作答、模糊和未知模式不计入有效样本。独立作答和独立复测计入主指标。按知识点和错误类别分组，类别相同不保证根因相同。计划先按出错天数降序再按到期日升序，依据最近一次错题，最近独立作答错后 2 天或做对后 7 天建议复测。复测需另建记录。没有自动校验复测题是否为未见过的变式。

状态为可解释的产品规则，并非经过校准的概率。最近三次独立作答都正确、跨至少七天且最后一次是复测才标稳定掌握。最近一次正确但未达门槛标初步掌握。曾答对又错标需要复习，否则连续跨日出错标存在困难，单日错标待验证。只有辅助成功标正在学习。所有判断随筛选范围重新计算。

## 验证范围

测试使用临时数据库和模拟外部响应，覆盖认证隔离、图片处理、计次、长历史全量统计、手选与日期范围、教师纠错、版本冲突、下载、复测及教学简报。未验证具体供应商的模型质量和真实 Supabase 表策略。切换流量前请用脱敏样本做真实联调。前端需求见 FRONTEND_PROMPT.md。
