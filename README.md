# Retarget Pro

Retarget Pro 是面向 Maya 2026 的半规范人形双足动作重定向工具。纯计算代码位于
`retarget_pro/core`，Maya 场景操作位于 `retarget_pro/maya_adapter`，PySide 界面位于
`retarget_pro/ui`。

## 支持范围

- 正式支持 Autodesk Maya 2026、Python 3.11、PySide6 和 Maya 自带 `fbxmaya` 插件。
- 面向半规范人形双足骨架。
- 不承诺四足、任意未知骨架、完整 IK 或 HumanIK 复刻。
- 仓库不包含 Maya 场景、FBX、演示资产或其他大型导出文件。

## 安装

将仓库根目录加入 Maya 的 Python 路径。在 Maya Python Console 中执行：

```python
import retarget_pro
retarget_pro.launch()
```

也可以同时打开单文件窗口和批量窗口：

```python
import retarget_pro
single_window = retarget_pro.launch()
batch_window = retarget_pro.launch_batch_window()
```

单文件窗口的 Tools 菜单可以安装或更新 Shelf 按钮。批量窗口支持扫描 `.fbx` 和 `.bvh`，
逐项执行任务并导出结果；单项失败不会阻断后续任务。

## 核心测试

在普通 Python 环境中安装开发依赖后运行：

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest tests/core
```

`tests/core` 不需要安装或启动 Maya。Maya 集成测试需要在 Maya 2026 的 `mayapy` 环境中
运行，并且需要调用方提供测试场景或相应资产：

```powershell
python tools/run_maya_tests.py tests/maya
```

默认 pytest 配置只收集 `tests/core`，避免普通 Python 环境误收集 Maya 测试。

## Python 命令行

Maya 自带 Python 可调用无界面的命令行入口：

```powershell
mayapy -m retarget_pro.cli --help
mayapy -m retarget_pro.cli inspect --help
mayapy -m retarget_pro.cli retarget --help
```

`retarget_pro.cli` 支持场景检查、重定向、烘焙、范围替换和 FBX 导出。完整参数以命令行的
`--help` 输出为准。

## 目录

```text
retarget_pro/core          纯 Python 数据模型、数学和重定向计算
retarget_pro/maya_adapter  Maya 场景读取、预览、烘焙和导出
retarget_pro/ui            PySide6 界面与工作流编排
tests/core                 不依赖 Maya 的核心测试
tests/maya                 需要 Maya 2026 的集成测试
tools                     Maya 环境检查和测试入口
```
