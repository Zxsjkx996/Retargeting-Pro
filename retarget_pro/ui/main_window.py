"""Retarget Pro workflow shell with a localizable Maya window."""

from __future__ import annotations

import json
import warnings
from pathlib import Path

from retarget_pro.maya_adapter.controller import WorkflowController
from retarget_pro.core.types import MappingEntry, MappingSet
from retarget_pro.core.skeleton import OPTIONAL_ROLE_FEATURES, REQUIRED_ROLES

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:  # Maya versions that still bundle PySide2.
    from PySide2 import QtCore, QtGui, QtWidgets  # type: ignore[no-redef]


WINDOW_OBJECT_NAME = "RetargetProWindow"
_WINDOW: "RetargetProWindow | None" = None

_LANGUAGES = ("zh", "en")
_TEXT = {
    "zh": {
        "window_title": "Retarget Pro",
        "brand_subtitle": "动作重定向工作流",
        "workflow": "工作流",
        "tools_menu": "工具",
        "install_shelf": "安装到 Shelf",
        "open_batch": "打开批量重定向",
        "shelf_installed": "Retarget Pro Shelf 按钮已安装。",
        "shelf_updated": "Retarget Pro Shelf 按钮已更新。",
        "language": "语言",
        "scene_status": "当前场景：待扫描",
        "shell_badge": "工作流就绪",
        "status_ready": "工作流已就绪，请刷新场景开始",
        "source_target_error": "源骨架和目标骨架必须不同。",
        "output_path_required": "请输入 FBX 输出路径。",
        "step_notes": (
            "刷新场景后选择源骨架和目标骨架。",
            "检查自动映射；必要时修改目标关节。",
            "设置参考帧和要处理的动画帧范围。",
            "选择是否保留水平 Root Motion。",
            "先计算缓存，再预览或烘焙关键帧。",
            "填写输出路径并导出 FBX。",
            "查看计算摘要，必要时保存结果报告。",
        ),
        "calculate": "计算",
        "preview": "预览",
        "refresh_scene": "刷新场景",
        "source": "源骨架根节点",
        "target": "目标骨架根节点",
        "mapping_source": "源关节",
        "mapping_target": "目标关节",
        "mapping_waiting": "请先刷新场景，再计算自动映射。",
        "mapping_ready": "映射已就绪：已分配 {count} 个关节。",
        "mapping_incomplete": "映射未完成：缺少必填源/目标关节。",
        "mapping_duplicate": "映射冲突：一个目标关节被重复使用。",
        "scan_mapping": "扫描映射",
        "apply_mapping": "使用修正后的映射",
        "template_name": "模板文件名",
        "save_template": "保存模板",
        "load_template": "加载模板",
        "template_saved": "模板已保存：{path}",
        "template_loaded": "模板已加载：{path}",
        "template_similar": "模板为相似匹配，是否确认应用？",
        "replace_title": "目标已有动画",
        "replace_message": "选定范围内检测到目标动画。是否替换这些关键帧？",
        "replace_cancelled": "已取消烘焙，目标动画未修改。",
        "source_reference": "源参考帧",
        "target_reference": "目标参考帧",
        "start_frame": "起始帧",
        "end_frame": "结束帧",
        "find_pose_candidates": "查找姿态候选",
        "pose_selected": "已选择 {pose} 姿态候选帧：{frame}（置信度 {confidence:.2f}）",
        "pose_none": "未找到满足条件的 T/A 姿态候选帧。",
        "preserve_root": "保留 Root Motion",
        "in_place": "原地化模式",
        "apply_grounding": "执行 Root 接地修正",
        "apply_ankle": "启用脚踝接地补偿",
        "simplify_root_motion": "简化 Root Motion 曲线",
        "simplification_profile": "简化配置",
        "profile_baseline": "基线",
        "profile_walk": "慢速位移",
        "profile_run": "快速位移",
        "profile_in_place": "原地动作",
        "ground_offset": "地面偏移",
        "ground_reference": "参考地面节点",
        "ground_reference_placeholder": "可选：场景中的平面或物体，留空使用脚底高度",
        "calculate_cache": "计算缓存",
        "start_preview": "开始预览",
        "stop_preview": "停止预览",
        "bake_range": "烘焙选中范围",
        "export_path": "FBX 输出路径",
        "export_fbx": "导出 FBX",
        "status_scene_ready": "场景扫描完成，请选择源骨架和目标骨架。",
        "status_calculated": "缓存计算完成，可以预览或烘焙。",
        "status_preview": "预览已启动，没有写入关键帧。",
        "status_baked": "烘焙完成，可以通过一次撤销回退。",
        "status_exported": "FBX 导出完成。",
        "report_empty": "完成计算后，这里会显示结果摘要。",
        "report_path": "结果报告路径",
        "save_report": "保存结果报告",
        "save_json_report": "保存量化 JSON",
        "save_root_motion_json": "保存 Root Motion JSON",
        "report_saved": "结果已保存到 TXT 文件。",
        "json_report_saved": "量化报告已保存到 JSON 文件。",
        "report_not_ready": "请先完成缓存计算。",
        "report_diagnostics": "诊断信息",
        "report_bake": "烘焙结果",
        "report_frames_written": "写入帧数",
        "report_joints_written": "写入关节数",
        "report_euler_filtered": "已执行 Euler Filter",
        "report_fbx_export": "FBX 导出",
        "report_output_path": "输出路径",
        "report_exported_nodes": "导出节点数",
        "report_grounding": "已执行 Root 接地修正",
        "report_ground_height": "地面高度",
        "report_grounding_frames": "接地帧数",
        "report_penetration_frames": "穿地帧数",
        "report_root_motion": "Root Motion 曲线",
        "report_root_motion_frames": "Root Motion 原始帧数",
        "report_root_motion_kept": "Root Motion 保留帧数",
        "report_simplification": "曲线简化",
        "report_simplification_errors": "简化误差（Max/RMS/P95）",
        "report_rotation_error": "旋转误差（Max/RMS/P95）",
        "report_simplification_passed": "简化阈值通过",
        "root_motion_json_saved": "Root Motion JSON 已保存。",
        "steps": (
            ("场景设置", "源骨架与目标骨架", "选择或导入源/目标骨架"),
            ("映射检查", "自动映射与手动修正", "确认关节对应关系"),
            ("参考帧与范围", "参考姿态与动画区间", "设置参考帧和计算范围"),
            ("接地与偏移", "Root Motion 与修正", "配置接地和偏移策略"),
            ("预览与烘焙", "缓存预览与关键帧", "预览结果并执行烘焙"),
            ("导出与结果", "FBX 与诊断信息", "导出文件并查看结果"),
            ("结果报告", "计算摘要与可选保存", "查看结果或保存为 TXT 文件"),
        ),
    },
        "en": {
        "window_title": "Retarget Pro",
        "brand_subtitle": "Animation retarget workflow",
        "workflow": "Workflow",
        "tools_menu": "Tools",
        "install_shelf": "Install to Shelf",
        "open_batch": "Open Batch Retarget",
        "shelf_installed": "Retarget Pro Shelf button installed.",
        "shelf_updated": "Retarget Pro Shelf button updated.",
        "language": "Language",
        "scene_status": "Scene: ready to scan",
        "shell_badge": "WORKFLOW READY",
        "status_ready": "Workflow ready; refresh the scene to begin",
        "source_target_error": "The source and target skeletons must be different.",
        "output_path_required": "Enter an FBX output path.",
        "step_notes": (
            "Refresh the scene, then choose the source and target roots.",
            "Review the automatic mapping and adjust target joints when needed.",
            "Set reference frames and the animation range to process.",
            "Choose whether horizontal root motion should be preserved.",
            "Calculate the cache before previewing or baking keys.",
            "Enter an output path and export the FBX file.",
            "Review the calculation summary and save a result report when needed.",
        ),
        "calculate": "Calculate",
        "preview": "Preview",
        "refresh_scene": "Refresh scene",
        "source": "Source root",
        "target": "Target root",
        "mapping_source": "Source joint",
        "mapping_target": "Target joint",
        "mapping_waiting": "Refresh the scene to calculate an automatic mapping.",
        "mapping_ready": "Mapping ready: {count} joints assigned.",
        "mapping_incomplete": "Mapping incomplete: required source/target joints are missing.",
        "mapping_duplicate": "Mapping conflict: a target joint is used more than once.",
        "scan_mapping": "Scan mapping",
        "apply_mapping": "Use reviewed mapping",
        "template_name": "Template file name",
        "save_template": "Save template",
        "load_template": "Load template",
        "template_saved": "Template saved: {path}",
        "template_loaded": "Template loaded: {path}",
        "template_similar": "The template is a similar match. Apply it?",
        "replace_title": "Target animation found",
        "replace_message": "Target animation exists in the selected range. Replace those keys?",
        "replace_cancelled": "Bake cancelled; target animation was not modified.",
        "source_reference": "Source reference frame",
        "target_reference": "Target reference frame",
        "start_frame": "Start frame",
        "end_frame": "End frame",
        "find_pose_candidates": "Find pose candidates",
        "pose_selected": "Selected {pose} pose candidate at frame {frame} (confidence {confidence:.2f})",
        "pose_none": "No T/A pose candidate met the configured threshold.",
        "preserve_root": "Preserve root motion",
        "in_place": "In-place mode",
        "apply_grounding": "Apply Root grounding",
        "apply_ankle": "Enable ankle grounding compensation",
        "simplify_root_motion": "Simplify Root Motion curve",
        "simplification_profile": "Simplification profile",
        "profile_baseline": "Baseline",
        "profile_walk": "Walk",
        "profile_run": "Run",
        "profile_in_place": "In-place",
        "ground_offset": "Ground offset",
        "ground_reference": "Ground reference node",
        "ground_reference_placeholder": "Optional plane or object; blank uses foot height",
        "calculate_cache": "Calculate cache",
        "start_preview": "Start preview",
        "stop_preview": "Stop preview",
        "bake_range": "Bake selected range",
        "export_path": "FBX output path",
        "export_fbx": "Export FBX",
        "status_scene_ready": "Scene scanned; choose source and target roots.",
        "status_calculated": "Cache calculated; preview and bake are available.",
        "status_preview": "Preview active; no keyframes were written.",
        "status_baked": "Bake complete; one undo chunk is available.",
        "status_exported": "FBX export complete.",
        "report_empty": "The result summary will appear here after calculation.",
        "report_path": "Result report path",
        "save_report": "Save result report",
        "save_json_report": "Save quantitative JSON",
        "save_root_motion_json": "Save Root Motion JSON",
        "report_saved": "The result was saved to a TXT file.",
        "json_report_saved": "Quantitative report saved to JSON.",
        "report_not_ready": "Calculate the cache before saving a report.",
        "report_diagnostics": "Diagnostics",
        "report_bake": "Bake result",
        "report_frames_written": "Frames written",
        "report_joints_written": "Joints written",
        "report_euler_filtered": "Euler Filter applied",
        "report_fbx_export": "FBX export",
        "report_output_path": "Output path",
        "report_exported_nodes": "Exported nodes",
        "report_grounding": "Root grounding applied",
        "report_ground_height": "Ground height",
        "report_grounding_frames": "Grounding frames",
        "report_penetration_frames": "Penetration frames",
        "report_root_motion": "Root Motion curve",
        "report_root_motion_frames": "Root Motion raw frames",
        "report_root_motion_kept": "Root Motion kept frames",
        "report_simplification": "Curve simplification",
        "report_simplification_errors": "Simplification error (Max/RMS/P95)",
        "report_rotation_error": "Rotation error (Max/RMS/P95)",
        "report_simplification_passed": "Simplification thresholds passed",
        "root_motion_json_saved": "Root Motion JSON saved.",
        "steps": (
            ("Scene setup", "Source and target skeletons", "Choose or import skeletons"),
            ("Mapping review", "Automatic mapping and fixes", "Confirm joint assignments"),
            (
                "Reference & range",
                "Reference pose and time span",
                "Set the reference frame and range",
            ),
            (
                "Grounding & offsets",
                "Root Motion and corrections",
                "Configure grounding and offsets",
            ),
            ("Preview & bake", "Cached preview and keys", "Preview the result and bake keys"),
            ("Export & result", "FBX and diagnostics", "Export the file and review results"),
            ("Result report", "Calculation summary and optional save", "Review or save the result as TXT"),
        ),
        },
}


class RetargetProWindow(QtWidgets.QMainWindow):
    """Provide the localized workflow window and connect it to the controller."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName(WINDOW_OBJECT_NAME)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
        self.setMinimumSize(860, 540)
        self.resize(1080, 680)
        self._language = "zh"
        self._active_step = 0
        self.controller = WorkflowController()
        self._skeleton_options: tuple[str, ...] = ()
        self._mapping_source_options: tuple[str, ...] = ()
        self._mapping_target_options: tuple[str, ...] = ()
        self._mapping_review_values: dict[str, tuple[str, str]] = {}
        self._mapping_review_defaults: dict[str, tuple[str, str]] = {}
        self._mapping_review_signature: tuple[str, str] | None = None
        self._last_bake_result: object | None = None
        self._last_export_result: object | None = None
        self._label_handles: dict[str, QtWidgets.QWidget] = {}
        self._script_job_ids: set[int] = set()
        self._step_buttons: list[QtWidgets.QPushButton] = []
        self._page_titles: list[QtWidgets.QLabel] = []
        self._page_descriptions: list[QtWidgets.QLabel] = []
        self._page_placeholder_titles: list[QtWidgets.QLabel] = []
        self._page_placeholder_bodies: list[QtWidgets.QLabel] = []
        self.destroyed.connect(self._clear_global_window)

        self._build_ui()
        self._apply_language()
        self._select_step(0)

    def _build_ui(self) -> None:
        """Create the presentation-only layout and its stable widget handles."""
        central_widget = QtWidgets.QWidget()
        central_widget.setObjectName("centralWidget")
        root_layout = QtWidgets.QVBoxLayout(central_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        top_bar = QtWidgets.QFrame()
        top_bar.setObjectName("topBar")
        top_layout = QtWidgets.QHBoxLayout(top_bar)
        top_layout.setContentsMargins(22, 14, 22, 14)
        top_layout.setSpacing(12)

        self.brand_title = QtWidgets.QLabel("Retarget Pro")
        self.brand_title.setObjectName("brandTitle")
        self.brand_subtitle = QtWidgets.QLabel()
        self.brand_subtitle.setObjectName("brandSubtitle")
        brand_layout = QtWidgets.QVBoxLayout()
        brand_layout.setSpacing(1)
        brand_layout.addWidget(self.brand_title)
        brand_layout.addWidget(self.brand_subtitle)
        top_layout.addLayout(brand_layout)
        top_layout.addStretch(1)

        self.scene_status = QtWidgets.QLabel()
        self.scene_status.setObjectName("sceneStatus")
        top_layout.addWidget(self.scene_status)
        self.language_label = QtWidgets.QLabel()
        self.language_label.setObjectName("languageLabel")
        top_layout.addWidget(self.language_label)
        self.language_combo = QtWidgets.QComboBox()
        self.language_combo.setObjectName("languageCombo")
        self.language_combo.addItem("中文", "zh")
        self.language_combo.addItem("English", "en")
        self.language_combo.currentIndexChanged.connect(self._on_language_changed)
        top_layout.addWidget(self.language_combo)
        root_layout.addWidget(top_bar)

        body = QtWidgets.QWidget()
        body_layout = QtWidgets.QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        sidebar = QtWidgets.QFrame()
        sidebar.setObjectName("sideBar")
        sidebar.setMinimumWidth(236)
        sidebar.setMaximumWidth(280)
        sidebar_layout = QtWidgets.QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(16, 20, 16, 16)
        sidebar_layout.setSpacing(10)
        self.workflow_label = QtWidgets.QLabel()
        self.workflow_label.setObjectName("sectionLabel")
        sidebar_layout.addWidget(self.workflow_label)

        step_group = QtWidgets.QButtonGroup(self)
        step_group.setExclusive(True)
        for index in range(7):
            button = QtWidgets.QPushButton()
            button.setObjectName("stepButton")
            button.setCheckable(True)
            button.setMinimumHeight(56)
            button.clicked.connect(lambda _checked=False, step=index: self._select_step(step))
            step_group.addButton(button, index)
            self._step_buttons.append(button)
            sidebar_layout.addWidget(button)
        sidebar_layout.addStretch(1)

        self.shell_badge = QtWidgets.QLabel()
        self.shell_badge.setObjectName("shellBadge")
        self.shell_badge.setAlignment(QtCore.Qt.AlignCenter)
        sidebar_layout.addWidget(self.shell_badge)
        body_layout.addWidget(sidebar)

        content = QtWidgets.QFrame()
        content.setObjectName("contentPanel")
        content_layout = QtWidgets.QVBoxLayout(content)
        content_layout.setContentsMargins(30, 26, 30, 22)
        content_layout.setSpacing(12)

        self.step_counter = QtWidgets.QLabel()
        self.step_counter.setObjectName("stepCounter")
        content_layout.addWidget(self.step_counter)
        self.current_step_title = QtWidgets.QLabel()
        self.current_step_title.setObjectName("currentStepTitle")
        content_layout.addWidget(self.current_step_title)
        self.current_step_description = QtWidgets.QLabel()
        self.current_step_description.setObjectName("currentStepDescription")
        self.current_step_description.setWordWrap(True)
        content_layout.addWidget(self.current_step_description)

        self.pages = QtWidgets.QStackedWidget()
        self.pages.setObjectName("stepPages")
        for index in range(7):
            page, page_parts = self._create_placeholder_page(index)
            self.pages.addWidget(page)
            self._page_titles.append(page_parts[0])
            self._page_descriptions.append(page_parts[1])
            self._page_placeholder_titles.append(page_parts[2])
            self._page_placeholder_bodies.append(page_parts[3])
        content_layout.addWidget(self.pages, 1)

        footer = QtWidgets.QFrame()
        footer.setObjectName("footerBar")
        footer_layout = QtWidgets.QHBoxLayout(footer)
        footer_layout.setContentsMargins(12, 10, 12, 10)
        self.status_label = QtWidgets.QLabel()
        self.status_label.setObjectName("statusLabel")
        footer_layout.addWidget(self.status_label)
        footer_layout.addStretch(1)
        self.calculate_button = QtWidgets.QPushButton()
        self.calculate_button.setObjectName("calculateButton")
        self.calculate_button.setEnabled(False)
        footer_layout.addWidget(self.calculate_button)
        self.preview_button = QtWidgets.QPushButton()
        self.preview_button.setObjectName("previewButton")
        self.preview_button.setEnabled(False)
        footer_layout.addWidget(self.preview_button)
        self.footer_hint = QtWidgets.QLabel("MAYA 2026")
        self.footer_hint.setObjectName("footerHint")
        footer_layout.addWidget(self.footer_hint)
        content_layout.addWidget(footer)
        body_layout.addWidget(content, 1)
        root_layout.addWidget(body, 1)

        self.setCentralWidget(central_widget)
        self._build_tools_menu()
        self.setStyleSheet(self._style_sheet())

    def _build_tools_menu(self) -> None:
        """Create independent batch-window and Shelf actions."""
        self.tools_menu = self.menuBar().addMenu("")
        self.tools_menu.setObjectName("toolsMenu")
        self.open_batch_action = QtGui.QAction(self)
        self.open_batch_action.setObjectName("openBatchAction")
        self.open_batch_action.triggered.connect(self._open_batch_window)
        self.tools_menu.addAction(self.open_batch_action)
        self.tools_menu.addSeparator()
        self.install_shelf_action = QtGui.QAction(self)
        self.install_shelf_action.setObjectName("installShelfAction")
        self.install_shelf_action.triggered.connect(self._install_to_shelf)
        self.tools_menu.addAction(self.install_shelf_action)

    def _create_placeholder_page(
        self, index: int
    ) -> tuple[QtWidgets.QWidget, tuple[QtWidgets.QLabel, ...]]:
        """Create one workflow page and attach only UI-to-controller controls."""
        page = QtWidgets.QWidget()
        page_layout = QtWidgets.QVBoxLayout(page)
        page_layout.setContentsMargins(0, 20, 0, 0)
        page_layout.setSpacing(10)

        page_title = QtWidgets.QLabel()
        page_title.setObjectName("pageTitle")
        page_layout.addWidget(page_title)
        page_description = QtWidgets.QLabel()
        page_description.setObjectName("pageDescription")
        page_description.setWordWrap(True)
        page_layout.addWidget(page_description)

        placeholder = QtWidgets.QFrame()
        placeholder.setObjectName("placeholderCard")
        placeholder_layout = QtWidgets.QVBoxLayout(placeholder)
        placeholder_layout.setContentsMargins(24, 26, 24, 26)
        placeholder_layout.setSpacing(9)
        if index not in (1, 3):
            placeholder_layout.addStretch(1)
        placeholder_title = QtWidgets.QLabel()
        placeholder_title.setObjectName("placeholderTitle")
        placeholder_title.setAlignment(QtCore.Qt.AlignCenter)
        placeholder_layout.addWidget(placeholder_title)
        placeholder_body = QtWidgets.QLabel()
        placeholder_body.setObjectName("placeholderBody")
        placeholder_body.setAlignment(QtCore.Qt.AlignCenter)
        placeholder_body.setWordWrap(True)
        placeholder_layout.addWidget(placeholder_body)
        if index in (1, 3):
            placeholder_title.setVisible(False)
            placeholder_body.setVisible(False)
        controls = QtWidgets.QFormLayout()
        controls.setContentsMargins(12, 12, 12, 12)
        controls.setHorizontalSpacing(14)
        controls.setVerticalSpacing(9)
        mapping_panel: QtWidgets.QWidget | None = None
        result_panel: QtWidgets.QWidget | None = None
        if index == 0:
            self.source_combo = QtWidgets.QComboBox()
            self.source_combo.setObjectName("sourceRootCombo")
            self.target_combo = QtWidgets.QComboBox()
            self.target_combo.setObjectName("targetRootCombo")
            refresh = QtWidgets.QPushButton()
            refresh.setObjectName("refreshSceneButton")
            refresh.clicked.connect(self._refresh_scene)
            controls.addRow(self._control_label("source"), self.source_combo)
            controls.addRow(self._control_label("target"), self.target_combo)
            controls.addRow(refresh)
            self._label_handles["refresh_scene"] = refresh
        elif index == 1:
            mapping_panel = QtWidgets.QWidget()
            mapping_panel.setObjectName("mappingReviewPanel")
            mapping_layout = QtWidgets.QVBoxLayout(mapping_panel)
            mapping_layout.setContentsMargins(0, 0, 0, 0)
            mapping_layout.setSpacing(8)
            self.mapping_status = QtWidgets.QLabel()
            self.mapping_status.setObjectName("mappingStatus")
            self.mapping_status.setWordWrap(True)
            mapping_layout.addWidget(self.mapping_status)
            self.mapping_table = QtWidgets.QTableWidget(0, 2)
            self.mapping_table.setObjectName("mappingTable")
            self.mapping_table.setHorizontalHeaderLabels(
                ["Source", "Target"]
            )
            mapping_header = self.mapping_table.horizontalHeader()
            mapping_header.setStretchLastSection(True)
            self.mapping_table.verticalHeader().setVisible(False)
            self.mapping_table.setMinimumHeight(150)
            self.mapping_table.setSizePolicy(
                QtWidgets.QSizePolicy.Expanding,
                QtWidgets.QSizePolicy.Expanding,
            )
            self.mapping_table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
            self.mapping_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            mapping_layout.addWidget(self.mapping_table, 1)
            scan = QtWidgets.QPushButton()
            scan.setObjectName("scanMappingButton")
            scan.setMinimumWidth(112)
            scan.clicked.connect(self._refresh_mapping_review)
            apply_mapping = QtWidgets.QPushButton()
            apply_mapping.setObjectName("applyMappingButton")
            apply_mapping.setMinimumWidth(160)
            apply_mapping.clicked.connect(self._apply_mapping_review)
            action_layout = QtWidgets.QHBoxLayout()
            action_layout.setContentsMargins(0, 2, 0, 0)
            action_layout.addStretch(1)
            action_layout.addWidget(scan)
            action_layout.addWidget(apply_mapping)
            mapping_layout.addLayout(action_layout)
            template_layout = QtWidgets.QHBoxLayout()
            self.template_name_edit = QtWidgets.QLineEdit("retarget_template.json")
            self.template_name_edit.setObjectName("templateNameEdit")
            save_template = QtWidgets.QPushButton()
            save_template.setObjectName("saveTemplateButton")
            save_template.clicked.connect(self._save_template)
            load_template = QtWidgets.QPushButton()
            load_template.setObjectName("loadTemplateButton")
            load_template.clicked.connect(self._load_template)
            template_layout.addWidget(self._control_label("template_name"))
            template_layout.addWidget(self.template_name_edit, 1)
            template_layout.addWidget(save_template)
            template_layout.addWidget(load_template)
            mapping_layout.addLayout(template_layout)
            self._label_handles["scan_mapping"] = scan
            self._label_handles["apply_mapping"] = apply_mapping
            self._label_handles["save_template"] = save_template
            self._label_handles["load_template"] = load_template
        elif index == 2:
            self.source_reference_spin = self._frame_spin()
            self.target_reference_spin = self._frame_spin()
            self.start_frame_spin = self._frame_spin()
            self.end_frame_spin = self._frame_spin()
            controls.addRow(self._control_label("source_reference"), self.source_reference_spin)
            controls.addRow(self._control_label("target_reference"), self.target_reference_spin)
            controls.addRow(self._control_label("start_frame"), self.start_frame_spin)
            controls.addRow(self._control_label("end_frame"), self.end_frame_spin)
            self.find_pose_button = QtWidgets.QPushButton()
            self.find_pose_button.setObjectName("findPoseCandidatesButton")
            self.find_pose_button.clicked.connect(self._find_pose_candidates)
            controls.addRow(self.find_pose_button)
        elif index == 3:
            self.preserve_root_checkbox = QtWidgets.QCheckBox()
            self.preserve_root_checkbox.setChecked(True)
            self.in_place_checkbox = QtWidgets.QCheckBox()
            self.apply_grounding_checkbox = QtWidgets.QCheckBox()
            self.apply_grounding_checkbox.setChecked(True)
            self.apply_ankle_checkbox = QtWidgets.QCheckBox()
            self.apply_ankle_checkbox.setChecked(False)
            self.simplify_root_motion_checkbox = QtWidgets.QCheckBox()
            self.simplify_root_motion_checkbox.setChecked(False)
            for checkbox in (
                self.preserve_root_checkbox,
                self.in_place_checkbox,
                self.apply_grounding_checkbox,
                self.apply_ankle_checkbox,
                self.simplify_root_motion_checkbox,
            ):
                checkbox.setMinimumHeight(28)
            self.simplification_profile_combo = QtWidgets.QComboBox()
            for profile in ("baseline", "walk", "run", "in_place"):
                self.simplification_profile_combo.addItem(profile, profile)
            self.ground_offset_spin = QtWidgets.QDoubleSpinBox()
            self.ground_offset_spin.setRange(-100000.0, 100000.0)
            self.ground_offset_spin.setDecimals(3)
            self.ground_offset_spin.setSingleStep(0.1)
            self.ground_offset_spin.setValue(0.0)
            self.ground_reference_edit = QtWidgets.QLineEdit()
            self.ground_reference_edit.setObjectName("groundReferenceEdit")
            self.ground_reference_edit.setPlaceholderText(
                str(_TEXT[self._language]["ground_reference_placeholder"])
            )
            settings_panel = QtWidgets.QWidget()
            settings_panel.setObjectName("groundingSettingsPanel")
            settings_layout = QtWidgets.QGridLayout(settings_panel)
            settings_layout.setContentsMargins(18, 18, 18, 18)
            settings_layout.setHorizontalSpacing(20)
            settings_layout.setVerticalSpacing(12)
            settings_layout.addWidget(self.preserve_root_checkbox, 0, 0, 1, 2)
            settings_layout.addWidget(self.apply_grounding_checkbox, 0, 2, 1, 2)
            settings_layout.addWidget(self.in_place_checkbox, 1, 0, 1, 2)
            settings_layout.addWidget(self.apply_ankle_checkbox, 1, 2, 1, 2)
            settings_layout.addWidget(self.simplify_root_motion_checkbox, 2, 0, 1, 2)
            settings_layout.addWidget(self._control_label("ground_offset"), 2, 2)
            settings_layout.addWidget(self.ground_offset_spin, 2, 3)
            settings_layout.addWidget(self._control_label("simplification_profile"), 3, 0)
            settings_layout.addWidget(self.simplification_profile_combo, 3, 1)
            settings_layout.addWidget(self._control_label("ground_reference"), 3, 2)
            settings_layout.addWidget(self.ground_reference_edit, 3, 3)
            settings_layout.setColumnStretch(1, 1)
            settings_layout.setColumnStretch(3, 2)
            controls.addRow(settings_panel)
        elif index == 4:
            self.progress_status = QtWidgets.QLabel()
            self.progress_status.setObjectName("progressStatus")
            self.progress_status.setWordWrap(True)
            calculate = QtWidgets.QPushButton()
            calculate.setObjectName("calculateCacheButton")
            calculate.clicked.connect(self._calculate_from_button)
            preview_button = QtWidgets.QPushButton()
            preview_button.setObjectName("workflowPreviewButton")
            preview_button.setEnabled(False)
            preview_button.clicked.connect(self._toggle_preview)
            bake_button = QtWidgets.QPushButton()
            bake_button.setObjectName("bakeRangeButton")
            bake_button.setEnabled(False)
            bake_button.clicked.connect(self._bake_workflow)
            controls.addRow(self.progress_status)
            controls.addRow(calculate, preview_button)
            controls.addRow(bake_button)
            self._label_handles["calculate_cache"] = calculate
            self._label_handles["start_preview"] = preview_button
            self._label_handles["bake_range"] = bake_button
        elif index == 5:
            self.export_path_edit = QtWidgets.QLineEdit()
            self.export_path_edit.setObjectName("exportPathEdit")
            export_button = QtWidgets.QPushButton()
            export_button.setObjectName("exportFbxButton")
            export_button.setEnabled(False)
            export_button.clicked.connect(self._export_workflow)
            controls.addRow(self._control_label("export_path"), self.export_path_edit)
            controls.addRow(export_button)
            self._label_handles["export_fbx"] = export_button
        elif index == 6:
            result_panel = QtWidgets.QWidget()
            result_layout = QtWidgets.QVBoxLayout(result_panel)
            result_layout.setContentsMargins(0, 0, 0, 0)
            result_layout.setSpacing(10)
            self.result_text = QtWidgets.QPlainTextEdit()
            self.result_text.setObjectName("resultText")
            self.result_text.setReadOnly(True)
            self.result_text.setPlaceholderText(str(_TEXT[self._language]["report_empty"]))
            result_layout.addWidget(self.result_text, 1)
            report_controls = QtWidgets.QHBoxLayout()
            self.report_path_edit = QtWidgets.QLineEdit()
            self.report_path_edit.setObjectName("reportPathEdit")
            save_report = QtWidgets.QPushButton()
            save_report.setObjectName("saveReportButton")
            save_report.clicked.connect(self._save_result_report)
            report_controls.addWidget(self.report_path_edit, 1)
            report_controls.addWidget(save_report)
            save_json_report = QtWidgets.QPushButton()
            save_json_report.setObjectName("saveJsonReportButton")
            save_json_report.clicked.connect(self._save_json_report)
            report_controls.addWidget(save_json_report)
            save_root_motion_json = QtWidgets.QPushButton()
            save_root_motion_json.setObjectName("saveRootMotionJsonButton")
            save_root_motion_json.clicked.connect(self._save_root_motion_json)
            report_controls.addWidget(save_root_motion_json)
            result_layout.addLayout(report_controls)
            self._label_handles["save_report"] = save_report
            self._label_handles["save_json_report"] = save_json_report
            self._label_handles["save_root_motion_json"] = save_root_motion_json
        if mapping_panel is not None:
            placeholder_layout.addWidget(mapping_panel, 1)
        elif result_panel is not None:
            placeholder_layout.addWidget(result_panel, 1)
        else:
            placeholder_layout.addLayout(controls)
            placeholder_layout.addStretch(1)
        page_layout.addWidget(placeholder, 1)
        return page, (page_title, page_description, placeholder_title, placeholder_body)

    @staticmethod
    def _frame_spin() -> QtWidgets.QSpinBox:
        spin = QtWidgets.QSpinBox()
        spin.setRange(-100000, 100000)
        spin.setValue(1)
        return spin

    @staticmethod
    def _control_label(key: str) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel()
        label.setObjectName("controlLabel_{}".format(key))
        label.setProperty("translation_key", key)
        return label

    def _style_sheet(self) -> str:
        """Return the self-contained visual style for the workflow shell."""
        return """
            QMainWindow, QWidget#centralWidget { background: #14181b; color: #e8eef0; }
            QFrame#topBar { background: #1b2124; border-bottom: 1px solid #303b41; }
            QLabel#brandTitle { color: #eef5f7; font-size: 16px; font-weight: 700; }
            QLabel#brandSubtitle, QLabel#sceneStatus, QLabel#languageLabel {
                color: #91a0a7; font-size: 11px;
            }
            QLabel#sceneStatus { padding: 7px 10px; border: 1px solid #35434a; border-radius: 5px; }
            QComboBox#languageCombo {
                min-width: 92px; padding: 6px 8px; border: 1px solid #46545b;
                border-radius: 5px; background: #151a1d;
            }
            QComboBox#languageCombo::drop-down { border: 0; width: 20px; }
            QComboBox#languageCombo QAbstractItemView {
                background: #20272b; color: #e8eef0; selection-background-color: #2d617d;
            }
            QFrame#sideBar { background: #171c1f; border-right: 1px solid #303b41; }
            QLabel#sectionLabel {
                color: #718088; font-size: 10px; font-weight: 700; letter-spacing: 1px;
            }
            QPushButton#stepButton {
                color: #aab7bc; text-align: left; padding: 10px 12px;
                border: 1px solid transparent; border-radius: 6px; background: transparent;
            }
            QPushButton#stepButton:hover { background: #20292e; color: #e6eef0; }
            QPushButton#stepButton:checked {
                color: #e9f7fc; background: #1d3847; border: 1px solid #3b718c;
            }
            QLabel#shellBadge {
                color: #64c6a9; background: #18332f; border: 1px solid #2d6759;
                border-radius: 5px; padding: 7px; font-size: 10px; font-weight: 700;
                letter-spacing: 1px;
            }
            QFrame#contentPanel { background: #14181b; }
            QLabel#stepCounter {
                color: #65b8e8; font-size: 10px; font-weight: 700; letter-spacing: 1px;
            }
            QLabel#currentStepTitle { color: #f0f4f5; font-size: 25px; font-weight: 700; }
            QLabel#currentStepDescription, QLabel#pageDescription {
                color: #91a0a7; font-size: 12px;
            }
            QLabel#pageTitle { color: #dce6e9; font-size: 15px; font-weight: 650; }
            QFrame#placeholderCard {
                background: #1b2124; border: 1px solid #303b41; border-radius: 7px;
            }
            QLabel#placeholderTitle { color: #c0cdd2; font-size: 16px; font-weight: 650; }
            QLabel#placeholderBody { color: #829198; font-size: 12px; max-width: 580px; }
            QComboBox, QSpinBox, QLineEdit {
                min-height: 30px; padding: 4px 8px; color: #e8eef0;
                background: #151a1d; border: 1px solid #3a484f; border-radius: 5px;
            }
            QComboBox:hover, QSpinBox:hover, QLineEdit:hover {
                border-color: #5b7180;
            }
            QComboBox:focus, QSpinBox:focus, QLineEdit:focus {
                border-color: #65b8e8; outline: none;
            }
            QComboBox:disabled, QSpinBox:disabled, QLineEdit:disabled {
                color: #66747b; background: #171b1d; border-color: #293237;
            }
            QComboBox::drop-down { width: 24px; border: 0; }
            QComboBox QAbstractItemView {
                background: #20272b; color: #e8eef0; border: 1px solid #46545b;
                selection-background-color: #2d617d; selection-color: #f4fbfd;
            }
            QCheckBox { spacing: 8px; color: #c8d3d7; padding: 4px 0; }
            QCheckBox::indicator {
                width: 15px; height: 15px; border: 1px solid #52636b;
                border-radius: 3px; background: #151a1d;
            }
            QCheckBox::indicator:hover { border-color: #65b8e8; }
            QCheckBox::indicator:checked { background: #2d90c5; border-color: #65b8e8; }
            QPushButton {
                min-height: 30px; padding: 5px 12px; color: #dce8eb;
                background: #20282c; border: 1px solid #43525a; border-radius: 5px;
            }
            QPushButton:hover { background: #29363d; border-color: #6a8795; }
            QPushButton:pressed { background: #182126; }
            QPushButton:focus { border-color: #65b8e8; }
            QPushButton:disabled {
                color: #68757b; background: #1a2022; border-color: #2a3438;
            }
            QPushButton#calculateButton, QPushButton#previewButton {
                color: #07141c; background: #65b8e8; border-color: #65b8e8;
                font-weight: 700; padding-left: 16px; padding-right: 16px;
            }
            QPushButton#calculateButton:hover, QPushButton#previewButton:hover {
                background: #86caff; border-color: #86caff;
            }
            QPushButton#calculateButton:disabled, QPushButton#previewButton:disabled {
                color: #68757b; background: #1d262a; border-color: #344147;
            }
            QLabel#mappingStatus, QLabel#progressStatus {
                padding: 7px 9px; color: #a7c0c9; background: #182329;
                border: 1px solid #2d566a; border-radius: 4px;
            }
            QTableWidget#mappingTable {
                gridline-color: #2b373c; color: #d6e1e4; background: #151a1d;
                alternate-background-color: #192024; border: 1px solid #35434a;
                border-radius: 5px;
            }
            QTableWidget#mappingTable::item { padding: 5px; }
            QHeaderView::section {
                color: #9eb0b7; background: #20282c; border: 0;
                border-bottom: 1px solid #35434a; padding: 6px 8px; font-weight: 700;
            }
            QPlainTextEdit#resultText {
                background: #151a1d; color: #d6e1e4; border: 1px solid #303b41;
                border-radius: 5px; padding: 8px; font-family: Consolas, monospace;
            }
            QPlainTextEdit#resultText:focus { border-color: #65b8e8; }
            QFrame#footerBar { background: #171c1f; border: 1px solid #2d373c; border-radius: 5px; }
            QLabel#statusLabel { color: #8ea0a7; font-size: 11px; }
            QLabel#footerHint { color: #5f7078; font-size: 10px; font-weight: 700; }
        """

    def _on_language_changed(self, index: int) -> None:
        """Apply the selected language without changing workflow state."""
        language = self.language_combo.itemData(index)
        if language not in _LANGUAGES:
            return
        self._language = str(language)
        self._apply_language()

    def _apply_language(self) -> None:
        """Refresh all visible labels from the active local language table."""
        text = _TEXT[self._language]
        self.setWindowTitle(str(text["window_title"]))
        self.brand_title.setText(str(text["window_title"]))
        self.brand_subtitle.setText(str(text["brand_subtitle"]))
        self.scene_status.setText(str(text["scene_status"]))
        self.language_label.setText(str(text["language"]))
        self.tools_menu.setTitle(str(text["tools_menu"]))
        self.open_batch_action.setText(str(text["open_batch"]))
        self.install_shelf_action.setText(str(text["install_shelf"]))
        self.workflow_label.setText(str(text["workflow"]))
        self.shell_badge.setText(str(text["shell_badge"]))
        self.status_label.setText(str(text["status_ready"]))
        self.calculate_button.setText(str(text["calculate"]))
        self.preview_button.setText(str(text["preview"]))
        for key, widget in self._label_handles.items():
            if key in text:
                widget.setText(str(text[key]))  # type: ignore[attr-defined]
        for widget in self.findChildren(QtWidgets.QWidget):
            key = widget.property("translation_key")
            if isinstance(key, str) and key in text:
                widget.setText(str(text[key]))  # type: ignore[attr-defined]
        if hasattr(self, "preserve_root_checkbox"):
            self.preserve_root_checkbox.setText(str(text["preserve_root"]))
            self.in_place_checkbox.setText(str(text["in_place"]))
            self.apply_grounding_checkbox.setText(str(text["apply_grounding"]))
            self.apply_ankle_checkbox.setText(str(text["apply_ankle"]))
            self.simplify_root_motion_checkbox.setText(str(text["simplify_root_motion"]))
            for index, profile in enumerate(("baseline", "walk", "run", "in_place")):
                self.simplification_profile_combo.setItemText(
                    index, str(text["profile_" + profile])
                )
            self.ground_reference_edit.setPlaceholderText(
                str(text["ground_reference_placeholder"])
            )
        if hasattr(self, "mapping_status") and not self.controller.state.workflow_result:
            self.mapping_status.setText(str(text["mapping_waiting"]))
        if hasattr(self, "mapping_table"):
            self.mapping_table.setHorizontalHeaderLabels(
                [str(text["mapping_source"]), str(text["mapping_target"])]
            )
        if hasattr(self, "report_path_edit"):
            self.report_path_edit.setPlaceholderText(str(text["report_path"]))
        if hasattr(self, "result_text"):
            self.result_text.setPlaceholderText(str(text["report_empty"]))
        if hasattr(self, "find_pose_button"):
            self.find_pose_button.setText(str(text["find_pose_candidates"]))
        if hasattr(self, "progress_status") and not self.controller.state.workflow_result:
            self.progress_status.setText(str(text["status_ready"]))

        steps = text["steps"]
        for index, step in enumerate(steps):
            title, meta, description = step
            self._step_buttons[index].setText("{:02d}  {}\n      {}".format(index + 1, title, meta))
            self._page_titles[index].setText(str(title))
            self._page_descriptions[index].setText(str(description))
            self._page_placeholder_titles[index].setText(str(title))
            self._page_placeholder_bodies[index].setText(str(text["step_notes"][index]))
        if hasattr(self, "result_text") and self.controller.state.workflow_result is not None:
            self._refresh_result_report()
        self._update_current_step_labels()

    def _set_status(self, key: str) -> None:
        """Show a localized non-blocking status message in the footer."""
        self.status_label.setText(str(_TEXT[self._language][key]))

    def _open_batch_window(self) -> None:
        """Open the batch window without closing or replacing the single-file window."""
        try:
            from retarget_pro.ui.batch_window import launch_batch_window

            launch_batch_window()
        except Exception as exc:
            self._show_exception(exc)

    def _install_to_shelf(self) -> None:
        """Install or update the Retarget Pro Shelf button through the Maya adapter."""
        try:
            from retarget_pro.maya_adapter import shelf

            result = shelf.install_to_shelf()
        except Exception as exc:
            self._show_exception(exc)
            return
        self._set_status("shelf_installed" if result.created else "shelf_updated")

    def _show_exception(self, exc: Exception) -> None:
        """Show stable diagnostics and the underlying reason instead of only an exception type."""
        diagnostic = getattr(exc, "diagnostic", None)
        if diagnostic is None:
            self.status_label.setText("{}: {}".format(type(exc).__name__, str(exc)))
            return
        reason = diagnostic.details.get("reason") if diagnostic.details else None
        message = "{}: {}".format(diagnostic.code, diagnostic.message)
        if reason:
            message = "{} ({})".format(message, reason)
        self.status_label.setText(message)

    def _refresh_scene(self) -> None:
        """Refresh skeleton candidates through the UI-neutral controller."""
        try:
            recommendation = self.controller.inspect_scene()
            self._skeleton_options = recommendation.source_options
            self.source_combo.clear()
            self.source_combo.addItems(list(recommendation.source_options))
            self.target_combo.clear()
            self.target_combo.addItems(list(recommendation.target_options))
            if recommendation.source_root:
                self.source_combo.setCurrentText(recommendation.source_root)
            if recommendation.target_root:
                self.target_combo.setCurrentText(recommendation.target_root)
            self._refresh_mapping_review()
            self._set_status("status_scene_ready")
        except Exception as exc:
            self._show_exception(exc)

    def _capture_mapping_review(self) -> None:
        """Remember current source/target dropdown values before rebuilding the table."""
        if not hasattr(self, "mapping_table"):
            return
        for row in range(self.mapping_table.rowCount()):
            source_combo = self.mapping_table.cellWidget(row, 0)
            target_combo = self.mapping_table.cellWidget(row, 1)
            if not isinstance(source_combo, QtWidgets.QComboBox):
                continue
            if not isinstance(target_combo, QtWidgets.QComboBox):
                continue
            key = source_combo.property("mapping_role_key")
            if not isinstance(key, str) or not key:
                continue
            self._mapping_review_values[str(key)] = (
                source_combo.currentText(),
                target_combo.currentText(),
            )

    @staticmethod
    def _mapping_combo(options: tuple[str, ...], value: str) -> QtWidgets.QComboBox:
        combo = QtWidgets.QComboBox()
        combo.addItem("")
        combo.addItems(list(options))
        if value:
            combo.setCurrentText(value)
        return combo

    def _update_mapping_row_statuses(self) -> None:
        """Refresh row states and the aggregate mapping status without touching Maya."""
        if not hasattr(self, "mapping_table"):
            return
        text = _TEXT[self._language]
        target_values: list[str] = []
        for row in range(self.mapping_table.rowCount()):
            target_combo = self.mapping_table.cellWidget(row, 1)
            if isinstance(target_combo, QtWidgets.QComboBox) and target_combo.currentText():
                target_values.append(target_combo.currentText())
        duplicate_targets = {
            value for value in target_values if target_values.count(value) > 1
        }
        missing_count = 0
        conflict_count = 0
        assigned_count = 0
        for row in range(self.mapping_table.rowCount()):
            source_combo = self.mapping_table.cellWidget(row, 0)
            target_combo = self.mapping_table.cellWidget(row, 1)
            if not isinstance(source_combo, QtWidgets.QComboBox):
                continue
            if not isinstance(target_combo, QtWidgets.QComboBox):
                continue
            key = str(source_combo.property("mapping_role_key") or "")
            source_value = source_combo.currentText()
            target_value = target_combo.currentText()
            automatic = self._mapping_review_defaults.get(key, ("", ""))
            if not source_value or not target_value:
                missing_count += 1
                note = str(text["mapping_incomplete"])
            elif target_value in duplicate_targets:
                conflict_count += 1
                assigned_count += 1
                note = str(text["mapping_duplicate"])
            elif (source_value, target_value) != automatic:
                assigned_count += 1
                note = ""
            else:
                assigned_count += 1
                note = ""
            source_combo.setToolTip(note)
            target_combo.setToolTip(note)
        if missing_count or conflict_count:
            if conflict_count:
                self.mapping_status.setText(str(text["mapping_duplicate"]))
            else:
                self.mapping_status.setText(str(text["mapping_incomplete"]))
        else:
            self.mapping_status.setText(
                str(text["mapping_ready"].format(count=assigned_count))
            )

    def _resize_mapping_columns(self) -> None:
        """Fit the two mapping columns to content without letting paths dominate the table."""
        header = self.mapping_table.horizontalHeader()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        self.mapping_table.resizeColumnsToContents()
        for column in (0, 1):
            width = max(180, min(420, self.mapping_table.columnWidth(column)))
            self.mapping_table.setColumnWidth(column, width)
        header.setStretchLastSection(True)

    def _refresh_mapping_review(self) -> None:
        """Show every required role and preserve reviewed dropdown values on rescans."""
        source_root = self.source_combo.currentText().strip()
        target_root = self.target_combo.currentText().strip()
        if not source_root or not target_root or source_root == target_root:
            return
        try:
            signature = (source_root, target_root)
            if self._mapping_review_signature == signature:
                self._capture_mapping_review()
            else:
                self._mapping_review_values.clear()
            mapping_result, sources, targets = self.controller.inspect_mapping(
                source_root, target_root
            )
            self._mapping_review_signature = signature
            self._mapping_source_options = sources
            self._mapping_target_options = targets
            self._mapping_review_defaults = {}
            self.mapping_table.setRowCount(0)
            roles = list(REQUIRED_ROLES)
            roles.extend(
                role
                for role in OPTIONAL_ROLE_FEATURES
                if role not in roles and mapping_result.role_entries.get(role)
            )
            for role in roles:
                role_entries = mapping_result.role_entries.get(role, ())
                rows = role_entries if role_entries else (None,)
                if not role_entries and role not in REQUIRED_ROLES:
                    continue
                for index, entry in enumerate(rows):
                    key = "{}#{}".format(role, index)
                    automatic = (
                        (entry.source_joint, entry.target_joint) if entry is not None else ("", "")
                    )
                    self._mapping_review_defaults[key] = automatic
                    selected = self._mapping_review_values.get(key, automatic)
                    source_value = selected[0] if selected[0] in sources else automatic[0]
                    target_value = selected[1] if selected[1] in targets else automatic[1]
                    row = self.mapping_table.rowCount()
                    self.mapping_table.insertRow(row)
                    source_combo = self._mapping_combo(sources, source_value)
                    target_combo = self._mapping_combo(targets, target_value)
                    source_combo.setProperty("mapping_role_key", key)
                    target_combo.setProperty("mapping_role_key", key)
                    source_combo.setToolTip(role)
                    target_combo.setToolTip(role)
                    source_combo.currentTextChanged.connect(
                        lambda _value: self._update_mapping_row_statuses()
                    )
                    target_combo.currentTextChanged.connect(
                        lambda _value: self._update_mapping_row_statuses()
                    )
                    self.mapping_table.setCellWidget(row, 0, source_combo)
                    self.mapping_table.setCellWidget(row, 1, target_combo)
            self._update_mapping_row_statuses()
            self._resize_mapping_columns()
        except Exception as exc:
            self.mapping_status.setText("{}: {}".format(type(exc).__name__, str(exc)))

    def _build_mapping_override(self) -> MappingSet | None:
        """Build reviewed entries, returning ``None`` after showing duplicate conflicts."""
        self._capture_mapping_review()
        entries: list[MappingEntry] = []
        targets: list[str] = []
        sources: list[str] = []
        for row in range(self.mapping_table.rowCount()):
            source_combo = self.mapping_table.cellWidget(row, 0)
            target_combo = self.mapping_table.cellWidget(row, 1)
            if not isinstance(source_combo, QtWidgets.QComboBox):
                continue
            if not isinstance(target_combo, QtWidgets.QComboBox):
                continue
            source_joint = source_combo.currentText().strip()
            target_joint = target_combo.currentText().strip()
            if not source_joint or not target_joint:
                continue
            sources.append(source_joint)
            targets.append(target_joint)
            entries.append(
                MappingEntry(
                    source_joint=source_joint,
                    target_joint=target_joint,
                    confidence=1.0,
                    manual=True,
                    reason="Reviewed in Retarget Pro UI",
                )
            )
        if len(targets) != len(set(targets)) or len(sources) != len(set(sources)):
            self.mapping_status.setText(str(_TEXT[self._language]["mapping_duplicate"]))
            self._update_mapping_row_statuses()
            return None
        return MappingSet(tuple(entries))

    def _apply_mapping_review(self) -> None:
        """Build a pure MappingSet from reviewed table values and recalculate the cache."""
        try:
            mapping_override = self._build_mapping_override()
            if mapping_override is not None:
                self._calculate_workflow(mapping_override=mapping_override)
        except Exception as exc:
            self._show_exception(exc)

    def _save_template(self, _checked: bool = False) -> None:
        """Persist the reviewed mapping without changing the current workflow cache."""
        try:
            mapping = self._build_mapping_override()
            if mapping is None:
                return
            path = self.controller.save_template(
                self.source_combo.currentText().strip(),
                self.target_combo.currentText().strip(),
                mapping,
                self.template_name_edit.text().strip(),
            )
            self.status_label.setText(
                _TEXT[self._language]["template_saved"].format(path=str(path))
            )
        except Exception as exc:
            self._show_exception(exc)

    def _load_template(self, _checked: bool = False) -> None:
        """Load a project-first template and place its mapping into the review table."""
        try:
            application = self.controller.load_template(
                self.source_combo.currentText().strip(),
                self.target_combo.currentText().strip(),
                self.template_name_edit.text().strip(),
            )
            if application.match.decision == "similar":
                answer = QtWidgets.QMessageBox.question(
                    self,
                    str(_TEXT[self._language]["load_template"]),
                    str(_TEXT[self._language]["template_similar"]),
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                )
                if answer != QtWidgets.QMessageBox.Yes:
                    return
            self._refresh_mapping_review()
            loaded_by_source = {
                self._leaf_name(entry.source_joint): entry for entry in application.mapping.entries
            }
            for row in range(self.mapping_table.rowCount()):
                source_combo = self.mapping_table.cellWidget(row, 0)
                target_combo = self.mapping_table.cellWidget(row, 1)
                if not isinstance(source_combo, QtWidgets.QComboBox):
                    continue
                if not isinstance(target_combo, QtWidgets.QComboBox):
                    continue
                entry = loaded_by_source.get(self._leaf_name(source_combo.currentText()))
                if entry is not None:
                    source_combo.setCurrentText(entry.source_joint)
                    target_combo.setCurrentText(entry.target_joint)
            self._capture_mapping_review()
            self._update_mapping_row_statuses()
            self.status_label.setText(
                _TEXT[self._language]["template_loaded"].format(path=str(application.path))
            )
        except Exception as exc:
            self._show_exception(exc)

    @staticmethod
    def _leaf_name(value: str) -> str:
        """Return a Maya joint leaf for matching a loaded template to UI rows."""
        return value.rsplit("|", 1)[-1].rsplit(":", 1)[-1]

    def _calculate_from_button(self, _checked: bool = False) -> None:
        """Handle the calculate button without forwarding Qt's checked-state boolean."""
        self._calculate_workflow()

    def _find_pose_candidates(self, _checked: bool = False) -> None:
        """Find and apply the highest-scoring source T/A pose candidate."""
        try:
            result = self.controller.find_pose_candidates(
                self.source_combo.currentText().strip(),
                self.start_frame_spin.value(),
                self.end_frame_spin.value(),
            )
            if not result.candidates:
                self.status_label.setText(str(_TEXT[self._language]["pose_none"]))
                return
            candidate = result.candidates[0]
            self.source_reference_spin.setValue(candidate.frame)
            self.status_label.setText(
                _TEXT[self._language]["pose_selected"].format(
                    pose=candidate.pose_type,
                    frame=candidate.frame,
                    confidence=candidate.confidence,
                )
            )
        except Exception as exc:
            self._show_exception(exc)

    def _calculate_workflow(self, mapping_override: MappingSet | None = None) -> None:
        """Collect primitive UI values and ask the controller to calculate a cache."""
        source_root = self.source_combo.currentText().strip()
        target_root = self.target_combo.currentText().strip()
        if not source_root or not target_root or source_root == target_root:
            self.status_label.setText(str(_TEXT[self._language]["source_target_error"]))
            return
        try:
            if mapping_override is None and hasattr(self, "mapping_table"):
                mapping_override = self._build_mapping_override()
                if mapping_override is None:
                    return
            result = self.controller.calculate(
                source_root,
                target_root,
                self.start_frame_spin.value(),
                self.end_frame_spin.value(),
                source_reference_frame=self.source_reference_spin.value(),
                target_reference_frame=self.target_reference_spin.value(),
                preserve_horizontal=not self.in_place_checkbox.isChecked(),
                mapping_override=mapping_override,
                apply_grounding=self.apply_grounding_checkbox.isChecked(),
                ground_offset=self.ground_offset_spin.value(),
                ground_reference_node=self.ground_reference_edit.text().strip() or None,
                apply_ankle_compensation=self.apply_ankle_checkbox.isChecked(),
                simplify_root_motion_enabled=self.simplify_root_motion_checkbox.isChecked(),
                simplification_profile=(
                    self.simplification_profile_combo.currentData() or "baseline"
                ),
            )
            self._last_bake_result = None
            self._last_export_result = None
            count = len(result.mapping.mapping.entries)
            self.mapping_status.setText(
                _TEXT[self._language]["mapping_ready"].format(count=count)
            )
            self.progress_status.setText(str(_TEXT[self._language]["status_calculated"]))
            self._label_handles["start_preview"].setEnabled(True)
            self._label_handles["bake_range"].setEnabled(True)
            self._label_handles["export_fbx"].setEnabled(True)
            self.calculate_button.setEnabled(True)
            self.preview_button.setEnabled(True)
            self._refresh_result_report()
            self._set_status("status_calculated")
            self._select_step(4)
        except Exception as exc:
            self._show_exception(exc)

    def _refresh_result_report(self) -> None:
        """Render the optional report page from the latest workflow outputs."""
        if not hasattr(self, "result_text"):
            return
        result = self.controller.state.workflow_result
        if result is None:
            self.result_text.clear()
            return
        text = _TEXT[self._language]
        diagnostics = result.diagnostics.to_dict()
        labels = (
            (
                "源骨架", "目标骨架", "帧范围", "缓存帧数", "映射关节数", "Root 比例",
                "接地处理", text["report_diagnostics"], text["report_bake"],
                text["report_frames_written"], text["report_joints_written"],
                text["report_euler_filtered"], text["report_fbx_export"],
                text["report_output_path"], text["report_exported_nodes"],
            ),
            (
                "Source", "Target", "Frame range", "Cached frames", "Mapped joints",
                "Root scale ratio", "Grounding", text["report_diagnostics"],
                text["report_bake"], text["report_frames_written"],
                text["report_joints_written"], text["report_euler_filtered"],
                text["report_fbx_export"], text["report_output_path"],
                text["report_exported_nodes"],
            ),
        )[self._language == "en"]
        lines = [
            "{}: {}".format(text["steps"][6][0], text["status_calculated"]),
            "",
            "{}: {}".format(labels[0], result.source_root),
            "{}: {}".format(labels[1], result.target_root),
            "{}: {} - {}".format(labels[2], result.start_frame, result.end_frame),
            "{}: {}".format(labels[3], len(result.cache.frames)),
            "{}: {}".format(labels[4], len(result.mapping.mapping.entries)),
            "{}: {:.6f}".format(labels[5], result.root_scale_ratio),
            "{}: {}".format(
                labels[6],
                text["report_grounding"]
                if result.grounding_result is not None
                else ("未执行" if self._language == "zh" else "Not run"),
            ),
            "{}: {}".format(
                text["report_root_motion"],
                "已生成" if self._language == "zh" else "Generated",
            ),
            "",
            "{}:".format(labels[7]),
            json.dumps(diagnostics, ensure_ascii=False, indent=2),
        ]
        if result.grounding_result is not None:
            grounding_report = result.grounding_result
            lines.extend(
                [
                    "",
                    "{}: {:.6f}".format(text["report_ground_height"], grounding_report.ground_y),
                    "{}: {}".format(
                        text["report_grounding_frames"], len(grounding_report.frames)
                    ),
                    "{}: {}".format(
                        text["report_penetration_frames"],
                        sum(1 for frame in grounding_report.frames if frame.penetration)
                    ),
                ]
            )
        if result.simplification_result is not None:
            metrics = result.simplification_result.metrics
            lines.extend(
                [
                    "",
                    "{}: {}".format(
                        text["report_simplification"],
                        "已应用" if result.simplification_result.applied else "未应用",
                    ),
                    "{}: {}".format(
                        text["report_root_motion_frames"], metrics.original_keyframes
                    ),
                    "{}: {}".format(
                        text["report_root_motion_kept"], metrics.simplified_keyframes
                    ),
                    "{}: {:.6f} / {:.6f} / {:.6f}".format(
                        text["report_simplification_errors"],
                        metrics.max_position_error_cm,
                        metrics.rms_position_error_cm,
                        metrics.p95_position_error_cm,
                    ),
                    "{}: {:.6f} / {:.6f} / {:.6f}".format(
                        text["report_rotation_error"],
                        metrics.max_rotation_error_degrees,
                        metrics.rms_rotation_error_degrees,
                        metrics.p95_rotation_error_degrees,
                    ),
                    "{}: {}".format(
                        text["report_simplification_passed"], metrics.passed
                    ),
                ]
            )
        if self._last_bake_result is not None:
            bake = self._last_bake_result
            lines.extend(
                [
                    "",
                    "{}:".format(labels[8]),
                    "  {}: {}".format(labels[9], getattr(bake, "frames_written", "")),
                    "  {}: {}".format(labels[10], getattr(bake, "joints_written", "")),
                    "  {}: {}".format(labels[11], getattr(bake, "euler_filtered", "")),
                ]
            )
        if self._last_export_result is not None:
            export = self._last_export_result
            lines.extend(
                [
                    "",
                    "{}:".format(labels[12]),
                    "  {}: {}".format(labels[13], getattr(export, "output_path", "")),
                    "  {}: {}".format(labels[14],
                        len(getattr(export, "exported_nodes", ()))
                    ),
                ]
            )
        self.result_text.setPlainText("\n".join(lines))

    def _save_result_report(self, _checked: bool = False) -> None:
        """Save the optional report page contents as UTF-8 text."""
        if self.controller.state.workflow_result is None:
            self.status_label.setText(str(_TEXT[self._language]["report_not_ready"]))
            return
        output = self.report_path_edit.text().strip()
        if not output:
            self.status_label.setText(str(_TEXT[self._language]["report_path"]))
            return
        try:
            path = Path(output).expanduser()
            if path.suffix.lower() != ".txt":
                path = path.with_suffix(".txt")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(self.result_text.toPlainText(), encoding="utf-8")
            self.report_path_edit.setText(str(path))
            self.status_label.setText(str(_TEXT[self._language]["report_saved"]))
        except (OSError, UnicodeError) as exc:
            self.status_label.setText("{}: {}".format(type(exc).__name__, str(exc)))

    def _save_json_report(self, _checked: bool = False) -> None:
        """Save the quantitative grounding report without claiming success when unavailable."""
        try:
            report = self.controller.build_grounding_report()
            output = self.report_path_edit.text().strip()
            if not output:
                self.status_label.setText(str(_TEXT[self._language]["report_path"]))
                return
            path = Path(output).expanduser()
            path = path.with_suffix(".json")
            path.parent.mkdir(parents=True, exist_ok=True)
            report.write_json(path)
            self.report_path_edit.setText(str(path))
            self.status_label.setText(str(_TEXT[self._language]["json_report_saved"]))
        except Exception as exc:
            self._show_exception(exc)

    def _save_root_motion_json(self, _checked: bool = False) -> None:
        """Save the extracted Root Motion curve and simplification evidence as JSON."""
        result = self.controller.state.workflow_result
        if result is None or result.root_motion_curve is None:
            self.status_label.setText(str(_TEXT[self._language]["report_not_ready"]))
            return
        output = self.report_path_edit.text().strip()
        if not output:
            self.status_label.setText(str(_TEXT[self._language]["report_path"]))
            return
        try:
            path = Path(output).expanduser()
            path = path.with_name(path.stem + "_root_motion.json")
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"root_motion": result.root_motion_curve.to_dict()}
            if result.simplification_result is not None:
                payload["simplification"] = result.simplification_result.to_dict()
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            self.status_label.setText(str(_TEXT[self._language]["root_motion_json_saved"]))
        except (OSError, TypeError, ValueError) as exc:
            self._show_exception(exc)

    def _toggle_preview(self) -> None:
        """Start or stop the cached preview without writing keyframes."""
        try:
            if self.controller.state.preview_controller is not None:
                self.controller.stop_preview()
                self._label_handles["start_preview"].setText(
                    str(_TEXT[self._language]["start_preview"])
                )
                self._set_status("status_calculated")
                return
            active = self.controller.start_preview()
            if active.script_job_id:
                self.register_script_job(active.script_job_id)
            self._label_handles["start_preview"].setText(
                str(_TEXT[self._language]["stop_preview"])
            )
            self._set_status("status_preview")
        except Exception as exc:
            self._show_exception(exc)

    def _bake_workflow(self) -> None:
        """Bake the calculated cache using the adapter's atomic write path."""
        try:
            replace_existing = False
            conflict = self.controller.inspect_target_conflict()
            if conflict.has_conflict:
                details = "{} - {}\n{}".format(
                    conflict.start_frame,
                    conflict.end_frame,
                    "\n".join(conflict.joints),
                )
                answer = QtWidgets.QMessageBox.warning(
                    self,
                    str(_TEXT[self._language]["replace_title"]),
                    "{}\n\n{}".format(
                        _TEXT[self._language]["replace_message"],
                        details,
                    ),
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                )
                if answer != QtWidgets.QMessageBox.Yes:
                    self.status_label.setText(str(_TEXT[self._language]["replace_cancelled"]))
                    return
                replace_existing = True
            result = self.controller.bake(replace_existing=replace_existing)
            self._last_bake_result = result
            self._refresh_result_report()
            self._set_status("status_baked")
            self.progress_status.setText(
                "{} ({} frames)".format(
                    _TEXT[self._language]["status_baked"], result.frames_written
                )
            )
        except Exception as exc:
            self._show_exception(exc)

    def _export_workflow(self) -> None:
        """Export the last calculated/baked target to the requested FBX path."""
        output_path = self.export_path_edit.text().strip()
        if not output_path:
            self.status_label.setText(str(_TEXT[self._language]["output_path_required"]))
            return
        try:
            result = self.controller.export(output_path)
            self._last_export_result = result
            self._refresh_result_report()
            self._set_status("status_exported")
            self.export_path_edit.setText(str(result.output_path))
        except Exception as exc:
            self._show_exception(exc)

    def _update_current_step_labels(self) -> None:
        """Update the header for the currently selected page."""
        title, _meta, description = _TEXT[self._language]["steps"][self._active_step]
        self.step_counter.setText(
            "STEP {:02d} / {:02d}".format(self._active_step + 1, len(self._step_buttons))
        )
        self.current_step_title.setText(str(title))
        self.current_step_description.setText(str(description))

    def _select_step(self, index: int) -> None:
        """Select a shell page and update the non-business status message."""
        if not 0 <= index < len(self._step_buttons):
            return
        self._active_step = index
        self._step_buttons[index].setChecked(True)
        self.pages.setCurrentIndex(index)
        self._update_current_step_labels()

    def register_script_job(self, job_id: int) -> None:
        """Register a Maya ``scriptJob`` for cleanup when this window closes."""
        if not isinstance(job_id, int) or job_id <= 0:
            raise ValueError("job_id must be a positive integer")
        self._script_job_ids.add(job_id)

    def _clear_global_window(self, *_args: object) -> None:
        """Drop the module-level reference after Qt destroys this window."""
        global _WINDOW
        if _WINDOW is self:
            _WINDOW = None

    def _cleanup_script_jobs(self) -> None:
        """Kill callbacks owned by this window and report unexpected cleanup failures."""
        if not self._script_job_ids:
            return

        try:
            import maya.cmds as cmds
        except ImportError as exc:
            warnings.warn(
                "Retarget Pro could not import maya.cmds while cleaning scriptJobs: {}".format(
                    exc
                ),
                RuntimeWarning,
            )
            self._script_job_ids.clear()
            return

        for job_id in tuple(self._script_job_ids):
            try:
                if cmds.scriptJob(exists=job_id):
                    cmds.scriptJob(kill=job_id, force=True)
            except (RuntimeError, TypeError) as exc:
                warnings.warn(
                    "Retarget Pro could not clean scriptJob {}: {}".format(job_id, exc),
                    RuntimeWarning,
                )
        self._script_job_ids.clear()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """Release Maya callbacks and the singleton reference before Qt closes the window."""
        try:
            self.controller.close()
        except Exception as exc:
            warnings.warn(
                "Retarget Pro could not stop its workflow controller: {}".format(exc),
                RuntimeWarning,
            )
        self._cleanup_script_jobs()
        self._clear_global_window()
        super().closeEvent(event)


def _find_existing_windows() -> list[RetargetProWindow]:
    """Return live top-level Retarget Pro windows, including reloaded instances."""
    windows: list[RetargetProWindow] = []
    for widget in QtWidgets.QApplication.topLevelWidgets():
        if widget.objectName() == WINDOW_OBJECT_NAME:
            windows.append(widget)  # type: ignore[arg-type]
    return windows


def launch() -> RetargetProWindow:
    """Open the singleton window, reusing an existing instance when called repeatedly."""
    global _WINDOW

    windows = _find_existing_windows()
    if _WINDOW is not None and not windows:
        try:
            _WINDOW.objectName()
        except RuntimeError:
            _WINDOW = None
        else:
            windows.append(_WINDOW)

    if windows:
        _WINDOW = windows[0]
        for duplicate in windows[1:]:
            duplicate.close()
        _WINDOW.show()
        _WINDOW.raise_()
        _WINDOW.activateWindow()
        return _WINDOW

    _WINDOW = RetargetProWindow()
    _WINDOW.show()
    _WINDOW.raise_()
    _WINDOW.activateWindow()
    return _WINDOW
