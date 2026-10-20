# Retarget Pro

Maya 2026 人形双足动作重定向工具。核心计算位于 `retarget_pro/core`，Maya 场景副作用位于
`retarget_pro/maya_adapter`，PySide 窗口只负责收集输入、调用控制器和展示状态；因此同一套
适配层既可以从 UI 使用，也可以从 Maya Python 命令行使用。

## 项目文档

- [产品需求与验收标准](docs/PRD.md)
- [MVP 开发需求与计划](docs/MVP.md)
- [V1 / V2 开发路线图](docs/ROADMAP.md)
- [当前开发与测试状态](docs/STATUS.md)
- [决策台账（已拍板 / 待拍板）](docs/DECISIONS.md)
- [Agent 开发工作流与命令矩阵](docs/AGENT_WORKFLOW.md)
- [人工验收手册](docs/VALIDATION.md)
- [资产结构与来源](docs/ASSETS.md)
- [兼容矩阵与发布边界](docs/COMPATIBILITY.md)
- [Maya 开发环境与命令](docs/environment.md)
- [开发工具说明](tools/README.md)

## Maya 启动入口

将仓库根目录加入 Maya Python 路径后执行：

```python
import retarget_pro
retarget_pro.launch()
```

正式支持 Maya 2026（内置 Python 3.11、PySide6 和 `fbxmaya`）。代码保留 PySide2 回退导入，
但 Maya 2023-2025 尚未完成运行时认证，不作支持承诺。

窗口打开后可使用 `工具 / Tools → 安装到 Shelf / Install to Shelf` 创建或更新 `Retarget Pro`
Shelf 按钮。重复安装会更新现有按钮，不会创建重复项；Shelf 按钮调用同一个
`retarget_pro.launch()` 入口。

单文件和批量窗口可以同时独立打开：

```python
import retarget_pro
single_window = retarget_pro.launch()
batch_window = retarget_pro.launch_batch_window()
```

也可以在单文件窗口的 `工具 / Tools` 菜单中选择 `打开批量重定向 / Open Batch Retarget`。
批量窗口扫描输入文件夹中的 `.fbx` / `.bvh`，以当前场景中的目标根骨架逐项导入、烘焙并导出
到输出文件夹；单项失败不会阻断后续任务，`取消待处理 / Cancel pending` 只取消尚未开始的项。

## V1 五分钟本地演示

前置条件：Maya 2026 已安装，仓库目录可被 Maya Python 导入。演示使用仓库内程序化生成的
本地资产，不需要下载第三方模型或动作。

1. 在仓库根目录运行 `& "D:\AllSoftWare\Maya2026\Maya2026\bin\mayapy.exe" tools\generate_v1_demo_assets.py`。
2. 在 Maya 中打开 `assets\v1_demo_scene.ma`，执行上面的 `retarget_pro.launch()`。
3. 依次点击“刷新场景”“扫描映射”，确认源为 `source:hips`、目标为 `target:hips`，再点击“计算缓存”。
4. 点击“开始预览”并播放 1..360 帧；确认预览没有写入关键帧。停止预览后点击“烘焙选中范围”。
5. 用一次 `Ctrl+Z` 验证烘焙可完整回退；重新计算并在“导出与结果”填写新的 `.fbx` 路径导出。

长时长性能验收使用 `tools\generate_v1_120fps_demo_asset.py` 生成的 120 FPS、1200 帧场景，
完整的人工步骤和失败判据见 [人工验收手册](docs/VALIDATION.md)。

## Maya Python 命令行入口

命令行入口不创建 PySide 窗口。使用 Maya 自带的 Python 运行：

```powershell
& "D:\AllSoftWare\Maya2026\Maya2026\bin\mayapy.exe" -m retarget_pro.cli inspect \
  --scene assets\v1_demo_scene.ma

& "D:\AllSoftWare\Maya2026\Maya2026\bin\mayapy.exe" -m retarget_pro.cli retarget \
  --scene assets\v1_demo_scene.ma --source "|source:hips" --target "|target:hips" \
  --start 1 --end 120 --bake --export tmp\v1_demo_retargeted.fbx
```

添加 `--json` 可输出机器可读的最终结果对象；Maya 启动和 FBX 插件仍可能在对象前输出自身
的启动日志。命令行支持 `--in-place`、`--replace-existing`、独立参考帧和任意帧范围。

## 开发测试

```powershell
# 纯核心测试，不需要 Maya
python -m pytest tests/core

# Maya 集成测试：统一入口，自动隔离 Maya 临时目录
python tools/run_maya_tests.py

# Maya 运行时环境检查
python tools/maya_environment_test.py

# 连接正在运行的 Maya（--launch-ui 可启动工具窗口）
python tools/maya_connection_test.py
```

默认 pytest 配置只运行 `tests/core`，Maya 集成测试必须显式运行。运行位置的完整对照表见 `docs/AGENT_WORKFLOW.md`，环境配置与 commandPort 细节见 `docs/environment.md`。

## V1 限制与资产说明

- V1 面向半规范人形双足骨架；不承诺四足、任意未知骨架、完整 IK 或 HumanIK 复刻。
- V1 接地是 Root-only 后处理；脚踝旋转补偿、BVH、批量任务和曲线清理属于 V2 范围。
- `assets/` 中的演示场景均由本项目使用 Maya 2026 程序化生成，仅用于本地开发和验收。
- `assets/demo_scene.ma` 不含第三方模型、贴图或动作数据，已确认允许公开使用；根据发布策略，正式发布包只包含源码和文档，不包含 `.ma`、FBX 或其他大型导出物。
- 本地演示场景可由仓库中的生成脚本重新创建；来源、结构和发布边界见 [资产说明](docs/ASSETS.md) 与 [兼容矩阵](docs/COMPATIBILITY.md)。
