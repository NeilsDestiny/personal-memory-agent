# Personal Memory Agent · 声记

P2（v0.2.0）提供录音上传、离线转录、摘要、时间戳回放、待办确认和 Markdown 导出。仅处理已获授权的素材。摘要及待办候选需人工复核。

## 组件

| 路径 | 用途 |
|---|---|
| `frontend/`、`backend/` | 静态页面和 FastAPI 接口，使用 SQLite 保存记录及任务 |
| `worker/`、`deploy/pma-worker.service` | 宿主机串行处理任务，按需启动断网推理容器 |
| `Dockerfile`、`requirements.txt`、`run-asr.sh`、`transcribe.py` | 构建及调用 `personal-memory-asr:p0`，使用 SenseVoice 和 FFmpeg |
| `p1.py`、`prompts/analysis.txt` | llama.cpp 推理、结构化输出约束及分析提示词 |
| `deploy/Dockerfile`、`deploy/requirements.txt` | Web 镜像 `personal-memory-web:p2`，容器名 `pma-web` |

## 环境与配置

目标环境为 Linux ARM64、Docker、Python 3 和 systemd。按脚本引用在本机准备模型、推理镜像和可写数据目录。权重及业务数据不随版本发布。Web 和执行器共用 `data/`，登录哈希通过 `secrets/auth` 只读挂载。

`deploy/install.sh.example` 是首次安装参考模板，会创建凭据、构建镜像并注册服务。使用前须核对工作目录、运行用户和网络参数。模板通过环境变量读取主机名 `PMA_HOST`、网卡 `PMA_INTERFACE`、私网监听地址 `PMA_BIND`、逗号分隔的来源 CIDR `PMA_NET` 及 Secure Cookie 开关 `PMA_HTTPS`（HTTPS 入口设为 `1`）。实际值仅在本地维护。

## 版本管理

主分支为 `main`，使用 `v主版本.次版本.修订号` 标签标记版本。提交前用 `git diff --cached --name-status` 和 `git diff --cached` 审查文件与内容。新目录和模板需显式加入白名单。禁止提交凭据、私有配置、模型、音频、转录、数据库及日志。推送代码不会触发部署。
