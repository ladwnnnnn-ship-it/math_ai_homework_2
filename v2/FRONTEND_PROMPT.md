# 可直接交给前端 AI 的任务

你是产品设计师兼前端工程师。请为一对一高中数学家教做一套中文、可运行、可联调的 Web 前端。教师在手机上拍作业，在电脑上对照原卷复核，课前用几分钟决定今天讲哪两道题、怎么检查学生是否真的会了。请自行设计视觉语言、导航、布局与交互。保留原 Streamlit 入口和 v2 后端，在独立 frontend/ 目录实现，交付源代码、启动文档和测试。优先使用 TypeScript，其他技术自行选择。

开始前读 v2/openapi.json、v2/fixtures.json、v2/README.md 和 v2/learning.py。OpenAPI 定义请求，fixtures 展示实际响应（部分响应没有详细 OpenAPI 类型）。接口没有 /api 前缀。若你只能看到这段话，先按下述契约完成带明确标记的本地演示，并把请求封装在可替换的数据层，列出还需联调的部分。不要杜撰已连接的服务。

## 关键体验

1. 登录和档案。真实模式使用 Supabase Auth 做注册、邮件确认、登录、会话刷新和退出。选中学生后始终显示学生与日期范围，切换时清空旧数据、取消过期请求。首次使用可建立学生档案。演示模式与真实数据隔离。
2. 上传。支持手机拍照、拖放、预览、删除和重新排序，1–9 张 JPEG/PNG，每张 ≤8 MiB 且 ≤2400 万像素，合计 ≤24 MiB。提醒遮盖个人信息与第三方处理。选择作业日期和作答方式，默认未知。请求进行中防重复提交，显示真实阶段，不伪造进度。长请求失败不要自动重复扣费。
3. 复核。桌面支持对照本地原图与逐题报告，手机可快速切换。原图仅本次可见，历史页不可假装可以回看。呈现题干、学生原步骤、首错与后续影响、评分条目、可能原因和解析，支持数学公式。教师可以改题、补漏、删除误识别题、改知识点和状态。模糊题突出展示。保存草稿与确认入统计分开，保存失败保留编辑并仅重试保存。允许下载报告。
4. 备课。首页先回答“今天该教什么”，显示需复测项、依据和具体追问。每条诊断可跳到作业原题。展示出错天数、独立正确数/样本量、辅助和订正表现、排除记录原因。样本不足时避免渲染成 0% 掌握度。可选两个等长日期区间并列比较，标明题目难度未校准。不把 AI 假设写成事实。按需生成教学简报，失败时保留基础统计。
5. 复测。教师可展示学生练习视图，先只显示题目，按需展开提示和解析。提供“记录这次复测”，独立复测走新的批改和保存流程，不覆盖原错题。学生视图仅限教师在场展示，不是独立账号或安全分享链接。
6. 历史。分页、按日期范围或手选记录分析，复核后同步更新。旧报告单列。管理员可用独立助教会话，明确单次请求不会自动携带历史。提供空白、离线、异常、无权限、会话失效和版本冲突处理。

## API 约定

- API 地址环境变量配置，开发默认 http://127.0.0.1:8000，前端使用 http://localhost:5173。所有业务请求带 Authorization: Bearer <Supabase access_token>。本地演示用 Bearer demo，禁用真实模型和旧库，可用 fixtures.grade 模拟返回并明确标示。前端只能持有公开配置。禁止暴露模型密钥、service_role、把作业发给额外分析工具或在注销后残留学生数据。
- GET /meta 返回 topics（键为可选主技能，值为前置技能数组）、errors、admin、demo、today。GET /students 返回 [{id,name}]，POST /students 发送 {name}。下文 S 代表 /students/{sid}。
- POST /grade 用 FormData 逐张 append 同名 files，浏览器生成 multipart 边界。返回 Report={title,questions}，尚未入库。题目字段参考 fixtures.grade，status 为 correct/wrong/unclear/blank，错题必须有 first_error、error_type、hint、check。改成非错题清空错误归因字段，模糊或空白清空 rubric。不要直接丢掉已有数据。
- PUT S/records/{rid}，新作业生成一次 crypto.randomUUID()，提交 {day:"YYYY-MM-DD",mode,confirmed,version:0,report}。mode 为 unknown/independent/assisted/correction/retest。首次保存返回 {id,version,score}，再编辑传最新 version。409 时 GET 详情比对并让人确认，避免覆盖。score 可能为 null，只有部分题计分时注明覆盖题数。
- GET S/records?offset=0&limit=20&start=YYYY-MM-DD&end=YYYY-MM-DD 返回 total、items。GET S/records/{rid} 返回详情，同路径加 /download 获取 Markdown，带鉴权 fetch 后用 Blob 下载。旧版 GET /legacy?offset=0&limit=10 返回 id,title,timestamp,result_text 列表。
- GET S/analysis 可传 start、end 和重复的 ids 参数，取交集。未传 ids 代表全选，手选为空时禁止请求。返回 summary、records、excluded、hits、total、topics、errors、plan。counts 每项为 [正确数,总数]，evidence 或 source 用 id 和 number 定位。按同样 query 调 POST S/coaching 返回 {reply}，会消耗额度。POST /admin/chat 用 FormData 的 message 和可选 files，返回 {reply}。
- 401 刷新或登录，403 无权限，409 冲突，413 图片超限，422 表单或格式错误，429 当日额度耗尽，502/503 外部服务异常。detail 可能是字符串或数组。所有模型文本按不可信内容处理，禁用原始 HTML 和外部图片加载，公式渲染禁用信任模式。

## 验收

请运行构建、类型检查和关键流程测试，在手机与桌面宽度验证公式、长题与键盘操作。用示例确认四份作业只有三道独立样本，答对一道，订正不抬高该比率。演示一次从分析跳到首错，教师改判后刷新统计，再创建新复测记录。验证切换学生不会串档、断网重试保存不会再次调用模型。说明哪些流程用真实接口、哪些用模拟数据。交付时附运行命令、关键页面截图、剩余风险。
