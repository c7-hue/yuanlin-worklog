> 新版入口和升级步骤见 [新版使用说明](新版使用说明.md)。

# 迹点 Worklog · 团队日报周报平台

面向小团队的内部工作汇报系统。使用 Django + MySQL，电脑和手机浏览器均可使用，支持 Docker 一键部署。

## 已实现功能

- 账号登录、退出和访问权限控制
- 日报：实际成果、预期交付物、完成状态、下一步计划、困难与协助
- 周报：对齐公司 Word 模板，包含重要成果、未完成原因、协调事项、风险、协助事项和下周 1–3 项优先工作
- 每人每天一份日报、每人每周一份周报，避免重复提交
- 修改和删除自己的汇报，不能修改或删除他人的汇报
- 团队日报按日期、成员筛选
- 团队日报支持前一天、后一天和任意历史日期回看
- 团队周报按周、成员筛选，支持历史周回看，并自动汇总当周日报
- 团队提交情况统计
- 日报、周报 CSV 导出（兼容 Excel 和中文）
- 管理后台：成员账号、部门、密码和汇报数据管理
- 所有在职成员均可查看彼此当前及历史汇报，普通成员只能编辑和删除自己的汇报。主管理员和汇报管理员可以管理全部已提交的汇报
- 响应式中文页面、健康检查、自动化测试
- “远聆”AI 小助手：全站右下角悬浮对话，可辅助整理日报和周报
- 员工采购申请：多物品明细、单价和数量、用途、申请原因与采购时间
- 采购预算审批：主管理员审批、退回或拒绝，金额以分存储，防止重复审批和自我审批
- 待购清单全员可见，待审批申请全员可编辑；已处理申请可由申请人重新编辑提交
- 在「采购审批 → 待买」管理待购清单，无需审批，全员可添加、编辑、标记已买和删除。原有 `/shopping/` 链接自动跳转到该标签。
- 采购时间最早可选三天前，审批中的修改会重新进入待审批
- 所有员工使用统一的固定顶部导航，退出按钮在桌面和移动端持续显示
- 日报与周报同名字段双向同步：今日完成 ↔ 当天计划、预期成果 ↔ 预期成果、困难 ↔ 困难、完成状态 ↔ 状态
- 个人中心修改密码、绑定或更换邮箱，原登录账号保持不变
- 个人中心可编辑姓名、所属部门和职务
- 邮箱注册、邮箱登录、验证码找回密码，支持 QQ、163 等常见邮箱
- “远聆”AI 小助手支持鼠标和触摸拖动，自动避让屏幕边缘
- 桌面及手机浏览器自适应，手机端无横向溢出

## 技术栈

- 后端：Python 3.13、Django 5.2 LTS
- 数据库：MySQL 8.0（utf8mb4）
- 页面：Django Templates、原生 CSS / JavaScript
- 部署：Docker Compose、Gunicorn；可在前面增加 Nginx / HTTPS

## 项目结构

```text
worklog/
├── config/                 # Django 配置和主路由
├── reports/                # 用户、日报、周报及业务逻辑
│   ├── management/commands/# 初始管理员创建命令
│   ├── migrations/         # 数据库迁移
│   └── tests.py            # 自动化测试
├── static/reports/         # 样式、脚本和图标
├── templates/              # 中文页面
├── compose.yaml            # Web + MySQL 部署编排
├── Dockerfile
└── .env.example            # 环境变量模板
```

## 方式一：Docker 部署（推荐服务器使用）

### 1. 准备配置

将整个 `worklog` 目录上传到服务器，进入目录后复制 `.env.example` 为 `.env`。

Windows PowerShell：

```powershell
Copy-Item .env.example .env
```

Linux：

```sh
cp .env.example .env
```

编辑 `.env`，至少设置：

```dotenv
DEBUG=False
SECRET_KEY=至少50位的随机字符串
ALLOWED_HOSTS=服务器IP,你的域名
DB_PASSWORD=给worklog数据库账号设置强密码
MYSQL_ROOT_PASSWORD=给MySQL的root设置另一个强密码
DJANGO_SUPERUSER_USERNAME=admin
DJANGO_SUPERUSER_PASSWORD=网站管理员的初始强密码
DJANGO_SUPERUSER_DISPLAY_NAME=系统管理员
```

可用 Python 生成随机 `SECRET_KEY`：

```sh
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

### 2. 启动

```sh
docker compose up -d --build
docker compose ps
```

首次启动会自动：

1. 启动 MySQL 8.0，并创建 `worklog` 数据库和账号。
2. 执行数据库迁移，创建所有数据表。
3. 收集静态文件。
4. 根据环境变量创建初始管理员（已存在则跳过，不重置密码）。

访问 `http://服务器IP:8000`。管理后台地址为 `/admin/`。

MySQL 数据保存在 Docker 的 `mysql_data` 数据卷中，重建 Web 容器不会丢失。数据库端口默认不暴露到服务器外部。

如果由 Nginx 反向代理，可在服务器 `.env` 设置 `APP_BIND=127.0.0.1`，让应用端口只允许本机访问。

### 3. 添加团队成员

1. 使用管理员账号登录，点击右上角“管理后台”。
2. 进入“用户” → “添加用户”。
3. 设置登录账号和密码，再填写姓名、部门。
4. 普通成员不要开启“工作人员状态”和“超级用户状态”。

管理员也可以直接在后台添加或修改汇报数据。

### 4. 更新与备份

更新代码后：

```sh
docker compose up -d --build
```

备份数据库：

```sh
docker compose exec db sh -c 'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" worklog' > worklog-backup.sql
```

正式给公司外部网络访问时，建议配置域名、Nginx 和 HTTPS，并在 `.env` 设置：

```dotenv
CSRF_TRUSTED_ORIGINS=https://你的域名
SECURE_COOKIES=True
```

## 方式二：连接电脑现有 MySQL 开发

### 1. 创建数据库和独立账号

使用本机 MySQL 管理员进入控制台：

```powershell
mysql -u root -p
```

将示例密码替换为自己的强密码后执行：

```sql
CREATE DATABASE worklog CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'worklog'@'localhost' IDENTIFIED BY '替换为强密码';
GRANT ALL PRIVILEGES ON worklog.* TO 'worklog'@'localhost';
FLUSH PRIVILEGES;
```

### 2. 配置并启动

```powershell
Copy-Item .env.example .env
```

编辑 `.env`：填写同一个 `DB_PASSWORD`，本地开发保持 `DEBUG=True`，并设置：

```dotenv
DB_HOST=localhost
```

然后运行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000
```

本机访问 `http://127.0.0.1:8000`，同一局域网内的同事可访问 `http://本机局域网IP:8000`（需放行 Windows 防火墙，并将局域网 IP 加入 `ALLOWED_HOSTS`）。

## 运行测试

测试可以使用临时 SQLite 数据库，不会影响 MySQL 中的真实数据：

```powershell
$env:DB_ENGINE = 'sqlite'
.\.venv\Scripts\python.exe manage.py test
Remove-Item Env:DB_ENGINE
```

Docker 环境可运行：

```sh
docker compose exec web python manage.py test
```

这会创建独立的测试数据库，不会清空正式数据库。

## 配置“远聆”AI 小助手

在本机或服务器的 `.env` 中配置 Kimi：

```dotenv
KIMI_API_KEY=你的Kimi密钥
KIMI_BASE_URL=https://api.kimi.com/coding/v1
KIMI_MODEL=k3.2-flash
```

密钥只会由 Django 后端读取，不会出现在 HTML、JavaScript 或 Git 仓库中。AI 请求只携带当前登录用户自己的近期汇报作为上下文，其他成员的数据不会被传入。

配置后，登录用户可点击页面右下角的“远聆”进行对话。AI 只提供建议和文本，不会直接保存、修改或删除汇报；生成内容需要成员核对后再提交。

## 配置邮箱验证码

注册、找回密码和个人中心绑定邮箱都使用 6 位数字验证码。验证码 10 分钟有效、只能使用一次，发送间隔为 60 秒，最多允许 5 次错误尝试。

本地开发可以使用控制台邮件后端，并将 `EMAIL_DEV_SHOW_CODE=True`，验证码会直接显示在页面上，方便测试。

生产环境请配置 SMTP：

```dotenv
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.qq.com
EMAIL_PORT=465
EMAIL_USE_SSL=True
EMAIL_USE_TLS=False
EMAIL_HOST_USER=你的发件邮箱
EMAIL_HOST_PASSWORD=你的邮箱SMTP授权码
DEFAULT_FROM_EMAIL=你的发件邮箱
EMAIL_DEV_SHOW_CODE=False
```

QQ 邮箱和 163 邮箱通常都可在邮箱设置中开启 SMTP 并生成授权码。授权码只放在服务器 `.env`，不要提交到 GitHub。

## 员工邀请码

管理员可在“邀请管理”中为指定邮箱生成一次性员工邀请码，支持设置有效期、撤销和复制。邀请码只能使用一次，可用于新员工注册，也可直接用于邀请码登录。

新员工使用邀请码登录后，会进入个人中心设置密码并确认邮箱。普通成员登录和找回密码不受邀请码影响。

## 其他体验优化

- 新建日报、待购记录和注册信息会在本机自动保存，切换页面后仍可继续填写，提交成功后清除草稿。
- 日报“下一步工作计划”会同步到明天的周计划，并支持双向预填。
- 密码框提供显示/隐藏小眼睛，密码错误以红色提醒显示。
- 远聆仅具有只读权限：默认读取当前用户数据，团队问题仅读取已发布内容，不读取私人草稿或账号凭据。

## 后续可扩展

当前版本优先保证简单、可靠、易部署。后续可以按需增加飞书/企业微信登录与提醒、附件、评论、周报自动草稿、PostgreSQL 支持等，不必提前引入 Redis 或复杂微服务。
