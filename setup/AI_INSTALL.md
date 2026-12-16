# RUAWeb 环境安装与部署指南（AI 执行流程）

本文档面向自动化 Agent 与部署人员，按步骤说明如何在 Linux x86-64 服务器上完成 RUAWeb 全部仿真后端的环境准备、资产链接、镜像构建与验证。

> **关键原则**：
> - 所有操作在仓库根目录 `RUAWeb/` 执行。
> - 大型资产全部通过 `setup/link_assets.py` 只读软链接到 `assets/`，禁止复制大资产到项目或污染官方子模块。
> - 验证时优先使用 `--verify` / `check.py` 和独立测试端口（如 `8624` / `8638`），避免干扰生产端口 `8621`。

---

## 0. 前置条件与环境变量

- 操作系统：Linux x86-64
- 基础工具：`git`、`git-lfs`、`bash`、`python3`（≥ 3.8）、`curl`、`tar`、`unzip`、`flock`、`sha256sum`
- 容器与驱动（GPU 平台需要）：Docker + BuildKit、NVIDIA Container Toolkit、支持 Vulkan 的 NVIDIA 驱动
- 连续模式高速 WebRTC 传输（可选）：在运行 `app/service.py` 的 Python 环境安装 `aiortc`（及 `av`）；未安装或使用纯 TCP `ssh -L` 转发时会自动回退 WebSocket
- 网络镜像（可选）：`HF_ENDPOINT`、`PIP_INDEX_URL`

常用可选环境变量：

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `HOST` | 监听地址（`0.0.0.0` 允许任意电脑通过 IP:端口直连） | `0.0.0.0` |
| `PORT` | 控制台端口 | `8621` |
| `BOX` | 复用已有 RoboDojo 容器名（留空则由脚本管理 `ruaweb-dojo-$PORT`） | 空 |
| `DOJO_GPU` / `ROBOTWIN_GPU` / `LAB_GPU` / `ROBOCOLISEUM_GPU` / `LIBERO_GPU` | 各后端使用的 GPU 编号 | `0`（RoboTwin 容器内默认见宿主机配置） |
| `DOJO_IMAGE` / `ROBOTWIN_IMAGE` / `LAB_IMAGE` / `ROBOCOLISEUM_IMAGE` | 覆盖默认镜像名 | 见各节 |

---

## 1. 初始化 Git 子模块

```bash
# 预览目录与主平台（必需）
git submodule update --init -- RoboSim
git submodule update --init --recursive -- benchmarks/RoboDojo benchmarks/RoboTwin

# 按需初始化其他平台子模块
git submodule update --init -- benchmarks/LIBERO benchmarks/RoboLab benchmarks/genie_sim
```

立即运行零 GPU 静态检查，确认前端与 `RoboSim` 数据完整：

```bash
python3 tests/web_assets.py
# 预期输出末行：862 tasks, 872 clips, 230 world views
```

---

## 2. 链接外部大资产（只读）

若本机已有共享资产目录，直接使用 `setup/link_assets.py` 建立软链接到 `assets/`（不会写入原目录）：

```bash
python3 setup/link_assets.py RoboDojo "<DOJO_ASSETS_DIR>"       # 含 Eval_Layout/RoboDojo/arx_x5/0、Robots/x5
python3 setup/link_assets.py RoboTwin "<TWIN_ASSETS_DIR>"       # 含 embodiments/aloha-agilex/config.yml、objects
python3 setup/link_assets.py RoboLab "<ROBOLAB_ASSETS_DIR>"     # 含 robots/franka_robotiq_2f_85_flattened.usd
python3 setup/link_assets.py RoboLab-offline "<OFFLINE_DIR>"    # 含 Rubber_Textured.mdl（或由 --fetch 生成）
python3 setup/link_assets.py genie_sim "<GENIESIM_ASSETS_DIR>"  # 含 robot
python3 setup/link_assets.py genie_sim-layouts "<LLM_TASK_DIR>" # 含 pick_block_color
```

> 若需首次从 Hugging Face 下载 RoboDojo / RoboTwin 资产，可设置 `DATA_ROOT` 后参考 `benchmarks/RoboDojo/scripts/init_assets.sh` 与 `benchmarks/RoboTwin/assets/_download.py` 下载并解压，再用上表命令链接。

---

## 3. 分平台安装与自检

### 3.1 RoboDojo（Isaac Sim 5.1）

1. **构建镜像**（若本机尚无 `ruaweb/robodojo:fbfbbcb`，或已有兼容容器可通过 `BOX=<容器名>` 复用）：
   ```bash
   bash setup/docker/build.sh dojo
   ```
2. **只读容器自检**：
   ```bash
   bash scripts/dojo_container.sh check
   # 预期输出包含：dojo imports and mounts OK
   ```
3. **验证任务清单**：
   ```bash
   python3 tests/catalog.py
   ```

### 3.2 RoboTwin 2.0（SAPIEN 3.0.0b1）

1. **构建镜像**（默认 `ruaweb/robotwin:bf44be5`，已有镜像可通过 `ROBOTWIN_IMAGE` 指定）：
   ```bash
   bash setup/docker/build.sh twin
   ```
2. **只读容器自检**：
   ```bash
   bash scripts/twin.sh check
   # 预期输出包含：twin imports and mounts OK
   ```

### 3.3 LIBERO 与 LIBERO-Pro 2.0（MuJoCo 3.2.3，无需 Isaac Sim）

1. 若已有离线归档 `evaluation.zip` 和 `assets.zip`，可软链接到 `assets/LIBERO-Pro/`；否则脚本自动下载并校验 SHA-256。
2. 安装共享 Python 3.11 虚拟环境与双工作器到 `runtime/{libero-build,libero,liberopro}`：
   ```bash
   bash setup/setup_libero.sh
   ```
   - 离线模式：`PIP_NO_INDEX=1 PIP_FIND_LINKS="$PWD/runtime/libero-build/downloads" bash setup/setup_libero.sh`
   - 安装脚本末尾会自动 `import` 两个 SDK 与 `mujoco`/`robosuite`/`numpy` 并校验版本。
3. 独立启动测试（不依赖 Isaac Sim，默认端口 `8638`）：
   ```bash
   LIBERO_GPU=0 PORT=8638 bash scripts/libero_web.sh start
   curl -fsS http://127.0.0.1:8638/health
   PORT=8638 bash scripts/libero_web.sh stop
   ```

### 3.4 RoboLab（DROID / Isaac Lab 2.3.2）

1. 若已有 `assets/RoboLab` 与 `assets/RoboLab-offline`，先只读校验再安装：
   ```bash
   bash setup/setup_lab.sh --verify
   bash setup/setup_lab.sh
   ```
   首次构建离线 USD 覆盖层使用：`bash setup/setup_lab.sh --fetch`
2. 独立测试（无需网页）：
   ```bash
   runtime/lab/python tests/lab_register.py
   python3 tests/lab_worker.py
   ```

### 3.5 RoboColiseum（Genie G2 / Isaac Lab 2.3.2，仅练习无官方评分）

1. 链接 `assets/genie_sim`、`assets/genie_sim-layouts` 及 `assets/genie_sim-index.json.gz` 后，校验并安装：
   ```bash
   bash setup/setup_robocoliseum.sh --verify
   bash setup/setup_robocoliseum.sh
   ```
   首次从 ModelScope 拉取缺失资产使用：`bash setup/setup_robocoliseum.sh --fetch --workers 6`
2. 独立测试：
   ```bash
   python3 tests/robocoliseum_protocol.py pick_block_color
   ```

---

## 4. 启动服务与整体验证

1. **启动控制台**（自动拉起已配置好的后端）：
   ```bash
   bash console.sh start
   curl -fsS http://127.0.0.1:8621/health
   ```
   - 若仅启动部分后端：`ROBOTWIN=0 RUA_BENCHMARKS=0 bash console.sh start`
   - 若复用已有容器：`BOX=<container_name> bash console.sh start`
2. **专用测试端口回归**（推荐用 `8624` 避免影响线上 `8621`）：
   ```bash
   PORT=8624 RD_STANDBY=0 bash console.sh start
   bash tests/run tests/geometry.py
   bash tests/run tests/direct.py 8624
   bash tests/run tests/twin_api.py 8624
   bash tests/run tests/bench_api.py 8624
   PORT=8624 bash console.sh stop
   ```
3. **清理与关闭**：
   ```bash
   bash console.sh stop
   bash console.sh status   # 确认服务已退出
   ```
