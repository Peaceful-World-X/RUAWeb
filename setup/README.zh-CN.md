<div align="center">
  <a href="https://github.com/Peaceful-World-X/RUAWeb">
    <img src="../web/icon.svg" width="88" height="88" alt="RUAWeb">
  </a>
  <h1>RUAWeb</h1>
  <p><a href="../README.md">English</a> · <strong>简体中文</strong></p>
  <p>面向<strong>多仿真环境</strong>的统一机器人网页交互控制台：一个页面串联 6 大实时仿真后端与 862 项任务，提供 <strong>1D 按键 / 2D 坐标板 / 6D 向量</strong> 与 <strong>单步 / 连续</strong> 多方式腕部控制。</p>
  <p>
    <a href="https://ruaweb.github.io/">🌐 在线预览</a>
    ·
    <a href="#快速启动">🚀 快速启动</a>
    ·
    <a href="#任务预览">📋 任务预览</a>
    ·
    <a href="AI_INSTALL.md">🛠️ AI 环境安装</a>
    ·
    <a href="#腕部控制说明">🎮 腕部控制</a>
  </p>
  <p>
    <a href="https://github.com/Peaceful-World-X/RUAWeb/stargazers"><img src="https://img.shields.io/github/stars/Peaceful-World-X/RUAWeb?style=flat&amp;label=Stars&amp;labelColor=6b5b52&amp;color=875239" alt="GitHub Stars"></a>
    <img src="https://visitor-badge.laobi.icu/badge?page_id=Peaceful-World-X.RUAWeb&amp;left_text=visits&amp;left_color=%236B5B52&amp;right_color=%23D97757" alt="访问量">
    <img src="assets/badges/simulators-zh.svg" alt="仿真后端 6">
    <img src="assets/badges/tasks-zh.svg" alt="任务数 862">
    <img src="assets/badges/controls-zh.svg" alt="控制模式 1D 2D 6D">
    <img src="assets/badges/python.svg" alt="Python 3.8+">
  </p>
</div>

![RUAWeb 双臂仿真控制台界面预览](assets/preview.png)

- **多仿真环境统一接入**：无缝切换 RoboDojo、RoboTwin 2.0、LIBERO、LIBERO-Pro 2.0、RoboLab 与 RoboColiseum 等后端，自动适配双臂 / 单臂机型与 862 项任务目录，支持 [在线静态界面预览](https://ruaweb.github.io/)。
- **多控制方式自由切换**：内置 **1D 按键与快捷键**、**2D 平面坐标板**、**6D 向量动作块**（最多 256 步），支持**单步精准追踪**与 **WebRTC / WebSocket 低延迟连续仿真**，配合三视角观测与 100 mm 测距网格。

## 支持平台

全部任务目录与预览媒体直接读取固定版本的 `RoboSim/` 子模块，项目内无任何重复拷贝目录。

| 平台 | 任务数 | 机型 | 状态 |
| --- | ---: | --- | --- |
| RoboDojo | 54 | ARX X5 双臂 | 实时仿真 + 双进程预加载 |
| RoboTwin 2.0 | 50 | ALOHA AgileX 双臂 | 实时仿真 (SAPIEN) |
| LIBERO | 130 | Franka Panda | 实时仿真 (MuJoCo) |
| LIBERO-Pro 2.0 | 40 | Franka Panda | 实时仿真 (MuJoCo) |
| RoboLab | 120 | Franka Panda + Robotiq 2F-85 | 实时仿真 (Isaac Lab) |
| RoboColiseum | 77（29 可运行） | Genie G2 OmniPicker 双臂 | 仅自由练习 |
| RoboCasa365 / EBench | 365 / 26 | 多机型 | 目录预览 |

## 任务预览

点击顶部 **选择仿真任务** 即可浏览 **8 大平台、862 个任务**，支持按能力维度（泛化、精度、记忆、长程、开放）筛选、搜索任务名/ID、预览成功演示与首帧画面、调节布局种子及规则（`自由练习` 无上限 / `评测模式` 官方步数），绿色圆点表示当前可直接启动的实时仿真后端；点击右上角 **RoboSim ↗** 还可打开 `/catalog/robosim/index.html` 独立数据集浏览页。

![RUAWeb 任务选择与预览弹窗](assets/task-picker.png)

![RoboSim 独立任务目录预览页](assets/robosim-page.png)

## 目录结构

```text
RUAWeb/
├── README.md        # 英文主页说明（根目录唯一 Markdown）
├── console.sh       # 唯一启动脚本：start | stop | status | logs
├── app/             # HTTP/WebSocket 服务、高速 JPEG 编码与进程调度
├── adapters/        # 6 个仿真后端适配器及 RoboSim 直读层 (_catalog.py)
├── web/             # 无构建前端控制台页面
├── scripts/         # 内部启动与容器/解释器包装脚本
├── setup/           # 环境安装专用目录（AI_INSTALL.md、Dockerfile、安装器与中文说明）
├── tests/           # 资源校验、清单测试、接口与浏览器回归
├── benchmarks/      # 官方仿真子模块
├── RoboSim/         # 预览媒体与任务目录子模块（唯一数据源）
└── assets/          # 外部大资产只读软链接目录（gitignored）
```

## 快速启动

首次部署请先阅读 [AI 环境安装流程](AI_INSTALL.md) 完成子模块初始化、资产软链接与容器准备，随后在仓库根目录执行：

```bash
bash console.sh start          # 后台启动（默认监听 0.0.0.0:8621），加 -f 可同时实时跟踪日志
bash console.sh logs           # 实时查看服务器日志（Ctrl+C 退出查看，不影响后台服务）
curl -fsS http://127.0.0.1:8621/health
```

服务默认监听 `0.0.0.0:8621`，可在任意电脑浏览器直接访问 `http://<服务器IP>:8621/`；新标签页打开会自动接管控制权（`RUA_TAKEOVER=1`）。若需限制仅本机访问，可设置 `HOST=127.0.0.1 RUA_LOCAL_ONLY=1`。

关闭服务并释放显存：

```bash
bash console.sh stop
```

主机私有配置可放入根目录 `.env` 或 `.env.<hostname>`（均已被 `.gitignore` 忽略），常用变量：`HOST`、`PORT`、`BOX`、`ROBOTWIN_IMAGE`、`ROBOTWIN_GPU`、`RUA_BENCHMARKS`、`RD_STANDBY`。

## 腕部控制说明

1. **选择任务**：按平台、类别或名称筛选任务（绿色表示后端已就绪），设置布局种子与规则（`Practice` 自由练习 / `Benchmark` 官方步数上限）后启动。
2. **世界坐标系与观测**：左侧显示三路 640 × 480 RGB 相机，支持放大与 100 mm 测距网格；下方实时展示关节角、腕部 link6 世界坐标（+X 右、+Y 前、+Z 上，mm / °）与夹爪开度。
3. **三种控制模式**：
   - **1D 按键（默认）**：支持 2 / 5 / 10 / 20 / 50 快捷步长与滑条调节，支持快捷按键（左臂 `WASDQE`/`ZXC`，右臂 `IKJLUO`/`BNM`；按住 `Shift` 点击方向键可同步控制夹爪）。
   - **2D 坐标板**：左右臂各配 10×10 平面板与垂直滑轨，切换「平移 XYZ」（X/Y + Z）或「旋转 RPY」（Roll/Pitch + Yaw），支持 ±5 / ±50 / ±100 量程、轴线吸附、松开即执行与 `0/1` 夹爪开合。
   - **6D 向量**：按 `L` / `R` 前缀输入 `X Y Z R P W [G]`（空格或 `-` 分隔）或 JSON 动作块（最多 256 步）。
4. **运行模式**：`Single step` 单步追踪直至到位（≤ 3 mm 且 ≤ 1.15°）；`Continuous` 持续推进仿真并实时推送低延迟预览画面。

| 1D 按键 | 2D 坐标板 | 6D 向量 |
| :---: | :---: | :---: |
| <img src="assets/ctrl-1d.png" alt="1D 按键控制面板" width="100%"> | <img src="assets/ctrl-2d.png" alt="2D 坐标板控制面板" width="100%"> | <img src="assets/ctrl-6d.png" alt="6D 向量控制面板" width="100%"> |

## 验证与测试

```bash
# 1. 前端与 RoboSim 862 项任务资源校验（无需 GPU）
python3 tests/web_assets.py

# 2. Python 静态与格式检查
ruff check . && ruff format --check .

# 3. 6D 解析器单元测试（需 Node.js）
node tests/browser/commands.cjs

# 4. RoboDojo 任务清单校验
python3 tests/catalog.py

# 5. 浏览器端到端回归（需在独立测试端口如 8624 运行）
cd tests/browser && node qa.cjs 8624 23 26 29
```

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=Peaceful-World-X/RUAWeb&type=date)](https://star-history.com/#Peaceful-World-X/RUAWeb&Date)
