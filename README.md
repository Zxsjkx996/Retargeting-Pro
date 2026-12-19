# Retarget Pro

Retarget Pro 是面向 Maya 2026 的半规范人形双足动作重定向工具。纯计算代码位于
`retarget_pro/core`，Maya 场景操作位于 `retarget_pro/maya_adapter`，PySide 界面位于
`retarget_pro/ui`。

## 演示视频

[观看或下载 Retarget Pro 演示视频](videos/maya_retargetpro.mp4)

## 支持范围

- 正式支持 Autodesk Maya 2026、Python 3.11、PySide6 和 Maya 自带 `fbxmaya` 插件。
- 面向半规范人形双足骨架。
- 不承诺四足、任意未知骨架、完整 IK 或 HumanIK 复刻。
- 仓库包含演示视频，不包含 Maya 场景、FBX 或其他测试场景资产。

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

## 主线功能与算法

### 1. 骨架扫描、自动映射与模板

工具把 Maya 关节层级转换为不含 Maya 对象的 `SkeletonSnapshot`，再执行纯 Python 校验和映射。
自动映射会去掉 DAG 路径与 namespace，统一左右侧命名，识别常见别名，并排除名称以
`twist`、`end`、`ik`、`pole` 结尾的辅助骨。候选关节按人形角色、层级深度、骨段长度和
稳定名称排序；spine 按从浅到深的层级顺序配对。

映射置信度为：

$$
C = \min\left(0.99, B + 0.04 I(d_s=d_t) + 0.01\frac{\min(L_s,L_t)}{\max(L_s,L_t)}\right)
$$

其中同名候选的基础分 $B=0.95$，别名或同角色候选的基础分 $B=0.80$；只有源、目标骨段
长度都大于 0 时才加入长度项。$d$ 是层级深度，$L$ 是骨段长度。

- 必填角色：hips、至少一根 spine、左右 upper/lower leg 和左右 foot。
- 可选角色：head、左右 upper/lower arm、hand、toe；缺少时允许继续，但相关能力降级。
- 必须是单根、无环、无断链的层级；重复关节名、未知父节点和断开的关节会阻断。
- 模板指纹去除 namespace，当前 schema 为 v2；只自动迁移 `v1 -> v2`，其他版本拒绝且不覆盖原文件。
- 模板相似度为 `共同关节数 / max(当前关节数, 模板关节数)`；相似度至少 0.6 且父子关系未变时可要求用户确认，根节点名变化时直接拒绝。

### 2. 参考姿态与 T/A Pose 候选

源骨架和目标骨架可以使用不同参考帧。采样时适配层临时切换 Maya 时间，并在成功、失败或
取消后恢复原时间。自动候选使用肩到肘、髋到膝的方向向量与 T/A Pose 期望方向计算夹角：

$$
S_{dir}=\operatorname{clamp}\left(1-\frac{\theta}{\pi/2},0,1\right)
$$

$$
S_{pose}=0.7\,\overline{S}_{arm}+0.3\,\overline{S}_{leg}
$$

- 默认候选阈值为 `0.75`；低于阈值只给出集中警告，不会静默采用。
- 帧号必须为整数；UI 输入非整数帧时按规则四舍五入并集中警告。
- 动画范围支持播放范围、可见时间滑块范围和手动范围；`start > end` 会阻断。
- 自动候选只是建议，最终参考帧仍由用户确认。

### 3. 参考姿态差值矩阵重定向

核心采用 row-major 存储、column-vector 运算的 4×4 仿射矩阵。对每个已映射关节，目标当前
矩阵按参考姿态差值计算：

$$
M_{t,current}=M_{t,ref}\,M_{s,ref}^{-1}\,M_{s,current}
$$

结果按目标关节自身的 Maya `rotateOrder` 转为 Euler 角。`jointOrient`、`rotateAxis` 和 Maya
矩阵约定的转换全部留在适配层，核心角度统一使用弧度。

- 非 Root 关节只输出旋转，局部平移强制为 0；检测到非 Root 平移动画时集中警告。
- 只支持 Y-up、正的统一静态 scale 和无 shear 的骨架。
- 非 Y-up、零/负 scale、非统一 scale、shear 或不可逆参考矩阵会阻断计算。
- 源和目标必须使用相同的 Maya 场景线性单位。
- 计算固定在整数帧上进行，不做非整数插值、时间缩放或自动时间重映射。

### 4. Root 位移、异比例缩放与 Root Motion

参考身高使用 hips 到所有有效脚底参考点的欧氏距离平均值：

$$
h=\frac{1}{N}\sum_{i=1}^{N}\left\|p_{foot_i}-p_{hips}\right\|_2,
\qquad r=\frac{h_{target}}{h_{source}}
$$

Root 位置使用固定比例映射：

$$
p_{target}(t)=p_{target,ref}+r\left(p_{source}(t)-p_{source,ref}\right)
$$

保留位移模式缩放 XYZ 位移；原地模式在缩放后清除 X/Z，只保留 Y 起伏。独立 Root Motion
曲线提取 X/Z 水平位置和 Yaw，并携带 `Alpha`、`Loop`、`SpeedScale` 三条 Meta 曲线。

- 参考身高必须是有限正数；接近 0 时阻断，比例必须大于 0。
- Root Motion 契约固定为 30 fps、cm、Y-up、scale `(1,1,1)`、顶层 Root、仅 Yaw。
- 每个整数帧必须有采样且帧号连续；Root 不能有父节点、约束或 IK 残留。
- Meta 曲线默认每帧值均为 `1.0`。
- 原地循环要求首末水平 Root 位置在 `1e-6` 容差内一致；不满足时拒绝转换。

### 5. 脚部触地、Root 接地和脚踝补偿

默认地面高度取目标参考姿态中最低脚底世界 Y，再加用户偏移；选择参考地面对象时改用其
采样高度。脚的垂直速度和接触条件为：

$$
v_y(t)=\frac{|y(t)-y(t-1)|}{\Delta frame}
$$

$$
contact(t)=[y(t)\le y_{ground}+0.1]\land[v_y(t)\le0.05]
$$

接触必须连续至少 2 帧才算稳定。Root 的原始抬升量和最终平滑修正为：

$$
c_{raw}(t)=\max\left(0,y_{ground}-\min_i y_{foot_i}(t)\right)
$$

$$
c(t)=\max\left(c_{raw}(t),\operatorname{mean}(c_{raw}(t-W+1\ldots t))\right),
\qquad W=3
$$

最终只对 Root Y 加上 $c(t)$，并逐帧确认所有脚底残差均不小于 0。双脚稳定但高度差大于
`0.05` scene units 时，按较低速度、较低高度、稳定名称的顺序选择支撑脚并产生警告。

脚踝补偿是 Root 接地之后的可选小角度线性近似。根据脚向量 $(x,y,z)$ 和剩余悬空量 $e$，
优先使用较长水平力臂：

$$
\Delta\theta_x=\frac{e}{z}\quad\text{或}\quad
\Delta\theta_z=-\frac{e}{x}
$$

- 接地默认值：速度阈值 `0.05` scene-units/frame、最短接触 `2` 帧、双脚误差 `0.05`、高度阈值 `0.1`、平滑窗口 `3` 帧、地面偏移 `0.0`。
- 地面偏移使用当前 Maya 场景单位；UI 显示 3 位小数，核心保留完整浮点值。
- Root-only 接地优先保证不穿地；`<1 cm` 悬空指标只适用于稳定支撑脚，无法保证高低不一致的双脚同时贴地。
- 脚踝补偿默认关闭；开启后最大旋转 `20°`，平滑窗口 `3` 帧，最小水平力臂 `1e-4` scene units。
- 脚踝向量缺失、力臂过小或达到限角时跳过/限幅并集中报告，不修改 Root 高度。

### 6. 偏移修正、关键帧简化与量化报告

模板可以保存 knee/elbow twist 旋转偏移及 shoulder/hip 平移偏移；所有偏移默认是 0。膝盖
外翻检测以髋到踝直线在膝盖高度处的期望 X 为基准，默认向内偏差阈值为 `0.05` scene units。
非 Root 平移告警的默认 epsilon 为 `1e-6`。

Root Motion 简化采用 Ramer–Douglas–Peucker 风格递归。对候选线段逐帧线性插值，计算世界
空间位置误差和展开后的 Yaw 误差；首末帧始终保留。位置 RMS 为：

$$
E_{RMS}=\sqrt{\frac{1}{N}\sum_{i=1}^{N}\left\|p_i-\hat p_i\right\|_2^2}
$$

默认简化关闭。启用后的预设为：

| 预设 | 最大位置误差 | 位置 RMS | 最大 Yaw 误差 | 采样间隔 |
|---|---:|---:|---:|---:|
| `baseline` | 0.5 cm | 0.3 cm | 0.3° | 1 帧 |
| `walk` | 1.0 cm | 0.5 cm | 0.5° | 2 帧 |
| `run` | 0.3 cm | 0.2 cm | 0.1° | 1 帧 |
| `in_place` | 0.05 cm | 0.05 cm | 0.1° | 1 帧 |

- 简化后关键帧少于原始数量的 30% 时回退原始曲线。
- 任一误差超限时先把容差乘以 `0.5` 重试；仍不合格则回退原始曲线。
- 验收报告逐帧记录脚底残差、最大误差、RMS、穿地帧、耗时和警告；默认脚底误差阈值为 `0.01` scene units。
- JSON 报告使用临时文件加原子替换写入，失败时不留下被截断的正式报告。

### 7. 缓存预览、原子烘焙和 FBX 导出

`RetargetJob` 只消费骨架快照、参考姿态、逐帧采样、映射和纯配置，输出确定性的内存缓存。
预览使用 Maya `timeChanged` 驱动读取缓存，不写关键帧。正式烘焙把清理旧范围和写入新曲线
放进同一个 undo chunk，成功后执行 Euler Filter；异常或取消时恢复任务前快照。

- 取消检查默认每 `1` 帧执行一次，取消时丢弃未完成缓存。
- 目标映射通道在选中范围内已有关键帧时默认阻断；明确选择替换后只改选中范围，范围外保留。
- 一次 Ctrl+Z 应完整撤销本次烘焙；预览停止后恢复临时驱动状态。
- FBX 只导出目标 joint hierarchy 和动画，并恢复用户原选择。
- 默认文件名为 `<输入文件名>_retargeted.fbx`；冲突时使用 `_retargeted1.fbx`、`_retargeted2.fbx`，绝不覆盖已有文件。
- 输出目录必须存在且可写，FBX 扩展名必须是 `.fbx`，Maya `fbxmaya` 插件必须可加载。

### 8. FBX/BVH 输入和批量任务

FBX 通过 Maya 自带 `fbxmaya` 导入；namespace 从文件名净化生成，冲突时追加递增数字。BVH
使用 Python 标准库解析 `HIERARCHY`、关节 `OFFSET`、原始 `CHANNELS` 顺序、`Frame Time`
和逐帧 motion，再由 Maya 适配层创建关节和关键帧。BVH rest pose 由层级 offset 累加得到：

$$
p_{joint}^{rest}=p_{parent}^{rest}+offset_{joint}
$$

- BVH 只支持 X/Y/Z position 与 rotation 六类标准 channel；channel 数量必须与每帧数据严格一致。
- `Frame Time` 必须为有限正数，帧数至少为 1，关节名必须唯一，声明帧之后不允许额外数据。
- 批量执行器顺序处理任务；每项拥有独立输入、输出、耗时、缓存和诊断。
- 单项失败不会阻断后续项目；取消只影响尚未开始的任务，并清理临时导入节点。
- 批量结果可输出确定性 JSON；不提供 CSV 报告。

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
