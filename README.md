# SmartLearn 课程知识图谱智能学习平台

## 当前能力

- 管理员创建用户、启用/禁用用户，并分配课程成员。
- 教师创建课程、上传 PDF/DOCX/TXT/Markdown 资料、查看页码片段、执行知识抽取和审核知识点。
- 学生只查看已分配课程，按前置关系获得学习路径，并把掌握进度保存到 MySQL。
- Neo4j 展示课程图谱，教师可维护知识点和关系类型。
- 问答支持 OpenAI 兼容接口；未配置模型密钥时会明确回退为关键词检索，并提示当前使用的模式。
- 管理员可查看操作审计日志；资料删除会校验课程成员权限。
- 普通 PDF、DOCX、TXT 和 Markdown 会自动切分；扫描版 PDF 需要先 OCR，系统会拒绝无文本资料并给出提示，不会生成空知识图谱。

## 启动依赖

1. 安装 Python 3.12 或更高版本、Node.js 20 或更高版本和 Docker Desktop。
2. 复制 `.env.example` 为 `.env`，填写 Neo4j、MySQL 和模型配置。
   推荐填写 `MYSQL_HOST`、`MYSQL_PORT`、`MYSQL_USER`、`MYSQL_PASSWORD` 和 `MYSQL_DATABASE`；系统会安全处理密码中的特殊字符。`MYSQL_ROOT_PASSWORD` 用于全新 Docker MySQL，需与 `MYSQL_PASSWORD` 保持一致。
3. 启动数据服务：

   ```powershell
   docker compose up -d mysql neo4j
   ```

   如果希望前后端也由 Docker 管理，可直接运行 `docker compose up -d`，然后访问 `http://127.0.0.1:5173`。

4. 在项目根目录安装后端依赖：

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r course-graph\requirements.txt
   ```

5. 启动后端：

   ```powershell
   $env:PYTHONPATH = "course-graph"
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --app-dir course-graph --reload --port 8000
   ```

6. 启动前端：

   ```powershell
   Set-Location course-graph\frontend
   npm install
   npm run dev
   ```

浏览器访问 `http://127.0.0.1:5173`。默认管理员账号为 `admin`，默认密码为 `admin123`，参赛前请立即修改或替换该账号。

## 模型配置

系统使用 OpenAI 兼容的 `/chat/completions` 接口。`.env` 中至少需要配置：

```dotenv
LLM_API_KEY=你的模型API密钥
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIMENSIONS=1536
```

如果使用其他兼容服务，只需替换 `LLM_BASE_URL` 和 `LLM_MODEL`。系统会优先请求 JSON 输出；服务不支持 `response_format` 时会自动降级重试并继续解析 JSON。未配置 `LLM_API_KEY` 时，知识抽取和问答会明确提示使用关键词降级方案，不会伪装成真实大模型结果。

### 知识点详情与 MongoDB

Docker Compose 会同时启动 MongoDB。知识图谱结构和关系仍保存在 Neo4j，课程成员与学习进度仍保存在 MySQL，知识点的摘要、详细解释、关键要点、例子和来源片段保存在 MongoDB。学生点击知识点后，页面会读取并展示 MongoDB 中的详细内容。

知识抽取会要求模型尽量覆盖至少 20 个知识点；如果资料中明确出现的术语不足，系统不会凭空编造，而会在抽取结果中提示补充资料。新增或重新抽取后，教师仍需逐个审核知识点。

## 系统体验流程

1. 管理员创建教师和学生账号。
2. 在“课程成员分配”中把教师和学生加入课程。
3. 教师上传课程资料并执行抽取，审核候选知识点。
4. 教师维护前置关系并重新打开学生账号。
5. 学生查看学习路径、标记掌握知识点，并提问验证来源片段。
