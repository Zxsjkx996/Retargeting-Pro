"""Maya batch-folder window coordinating the Maya batch adapter."""

from __future__ import annotations

from pathlib import Path

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:  # Maya versions that still bundle PySide2.
    from PySide2 import QtCore, QtGui, QtWidgets  # type: ignore[no-redef]


BATCH_WINDOW_OBJECT_NAME = "RetargetProBatchWindow"
_WINDOW: "BatchFolderWindow | None" = None
_LANGUAGES = ("zh", "en")
_TEXT = {
    "zh": {
        "title": "批量重定向",
        "subtitle": "文件夹队列 · 顺序处理",
        "shell_badge": "批量就绪",
        "language": "语言",
        "input_folder": "输入文件夹",
        "input_placeholder": "包含 FBX / BVH 文件的文件夹",
        "target": "目标骨架",
        "target_placeholder": "选择或输入当前场景目标根骨架",
        "output_folder": "输出文件夹",
        "report_path": "JSON 报告",
        "report_placeholder": "批量完成后自动生成的报告路径",
        "output_placeholder": "重定向 FBX 的输出位置",
        "browse": "浏览",
        "refresh_targets": "刷新目标",
        "queue": "批量队列",
        "queue_hint": "逐项导入 / 烘焙 / 导出",
        "headers": ("输入", "输出", "状态", "耗时", "诊断"),
        "waiting": "等待",
        "running": "运行中",
        "succeeded": "成功",
        "failed": "失败",
        "cancelled": "已取消",
        "scan": "扫描文件夹",
        "run": "运行批量任务",
        "cancel": "取消待处理",
        "status_ready": "选择输入、目标和输出文件夹后开始。",
        "status_scanned": "已发现 {count} 个输入文件。",
        "status_running": "正在处理批量任务，请勿关闭 Maya。",
        "status_done": "批量完成：成功 {succeeded}，失败 {failed}，取消 {cancelled}。",
        "status_report": "JSON 报告已保存：{path}",
        "status_cancel": "已请求取消，当前任务结束后停止后续任务。",
        "status_no_inputs": "输入文件夹中没有 FBX 或 BVH 文件。",
        "status_target": "请选择当前场景中的目标根骨架。",
        "status_error": "批量任务无法启动：{reason}",
        "no_diagnostic": "--",
    },
    "en": {
        "title": "Batch Retarget",
        "subtitle": "Folder queue · sequential processing",
        "shell_badge": "BATCH READY",
        "language": "Language",
        "input_folder": "Input folder",
        "input_placeholder": "Folder containing FBX / BVH files",
        "target": "Target skeleton",
        "target_placeholder": "Choose or enter a target root in the current scene",
        "output_folder": "Output folder",
        "report_path": "JSON report",
        "report_placeholder": "Report path generated after the batch",
        "output_placeholder": "Destination for retargeted FBX files",
        "browse": "Browse",
        "refresh_targets": "Refresh targets",
        "queue": "Batch queue",
        "queue_hint": "Import / bake / export per item",
        "headers": ("Input", "Output", "Status", "Duration", "Diagnostics"),
        "waiting": "Waiting",
        "running": "Running",
        "succeeded": "Succeeded",
        "failed": "Failed",
        "cancelled": "Cancelled",
        "scan": "Scan folder",
        "run": "Run batch",
        "cancel": "Cancel pending",
        "status_ready": "Choose input, target, and output folders to begin.",
        "status_scanned": "Found {count} input files.",
        "status_running": "Running batch tasks; keep Maya open.",
        "status_done": (
            "Batch complete: {succeeded} succeeded, {failed} failed, "
            "{cancelled} cancelled."
        ),
        "status_report": "JSON report saved: {path}",
        "status_cancel": "Cancellation requested; pending tasks will stop after the current task.",
        "status_no_inputs": "The input folder contains no FBX or BVH files.",
        "status_target": "Choose a target root skeleton in the current scene.",
        "status_error": "Batch could not start: {reason}",
        "no_diagnostic": "--",
    },
}


class BatchFolderWindow(QtWidgets.QMainWindow):
    """Run sequential FBX/BVH retarget tasks without owning the single-file window."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName(BATCH_WINDOW_OBJECT_NAME)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
        self.setMinimumSize(920, 560)
        self.resize(1120, 700)
        self._language = "zh"
        self._cancel_requested = False
        self._running = False
        self._task_rows: dict[str, int] = {}
        self._build_ui()
        self._apply_language()
        self._refresh_targets()

    def _build_ui(self) -> None:
        central = QtWidgets.QWidget()
        central.setObjectName("batchCentralWidget")
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QtWidgets.QFrame()
        header.setObjectName("batchHeader")
        header_layout = QtWidgets.QHBoxLayout(header)
        header_layout.setContentsMargins(24, 18, 24, 18)
        header_layout.setSpacing(14)
        title_group = QtWidgets.QVBoxLayout()
        title_group.setSpacing(2)
        self.title_label = QtWidgets.QLabel()
        self.title_label.setObjectName("batchTitle")
        self.subtitle_label = QtWidgets.QLabel()
        self.subtitle_label.setObjectName("batchSubtitle")
        title_group.addWidget(self.title_label)
        title_group.addWidget(self.subtitle_label)
        header_layout.addLayout(title_group)
        header_layout.addStretch(1)
        self.language_label = QtWidgets.QLabel()
        self.language_label.setObjectName("batchLanguageLabel")
        header_layout.addWidget(self.language_label)
        self.language_combo = QtWidgets.QComboBox()
        self.language_combo.setObjectName("batchLanguageCombo")
        self.language_combo.addItem("中文", "zh")
        self.language_combo.addItem("English", "en")
        self.language_combo.currentIndexChanged.connect(self._on_language_changed)
        header_layout.addWidget(self.language_combo)
        self.shell_badge = QtWidgets.QLabel()
        self.shell_badge.setObjectName("batchShellBadge")
        self.shell_badge.setAlignment(QtCore.Qt.AlignCenter)
        header_layout.addWidget(self.shell_badge)
        root.addWidget(header)

        body = QtWidgets.QWidget()
        body_layout = QtWidgets.QVBoxLayout(body)
        body_layout.setContentsMargins(24, 20, 24, 16)
        body_layout.setSpacing(14)
        settings = QtWidgets.QFrame()
        settings.setObjectName("batchSettings")
        settings_layout = QtWidgets.QGridLayout(settings)
        settings_layout.setContentsMargins(16, 14, 16, 14)
        settings_layout.setHorizontalSpacing(12)
        settings_layout.setVerticalSpacing(10)
        self.input_folder_label = self._label()
        self.input_folder_edit = QtWidgets.QLineEdit()
        self.input_folder_edit.setObjectName("batchInputFolderEdit")
        self.input_folder_edit.textChanged.connect(self._update_action_state)
        self.input_folder_button = self._action()
        self.input_folder_button.clicked.connect(self._browse_input)
        settings_layout.addWidget(self.input_folder_label, 0, 0)
        settings_layout.addWidget(self.input_folder_edit, 0, 1)
        settings_layout.addWidget(self.input_folder_button, 0, 2)
        self.target_label = self._label()
        self.target_combo = QtWidgets.QComboBox()
        self.target_combo.setObjectName("batchTargetCombo")
        self.target_combo.setEditable(True)
        self.target_combo.currentTextChanged.connect(self._update_action_state)
        self.refresh_targets_button = self._action()
        self.refresh_targets_button.clicked.connect(self._refresh_targets)
        settings_layout.addWidget(self.target_label, 1, 0)
        settings_layout.addWidget(self.target_combo, 1, 1)
        settings_layout.addWidget(self.refresh_targets_button, 1, 2)
        self.output_folder_label = self._label()
        self.output_folder_edit = QtWidgets.QLineEdit()
        self.output_folder_edit.setObjectName("batchOutputFolderEdit")
        self.output_folder_edit.textChanged.connect(self._update_action_state)
        self.output_folder_button = self._action()
        self.output_folder_button.clicked.connect(self._browse_output)
        settings_layout.addWidget(self.output_folder_label, 2, 0)
        settings_layout.addWidget(self.output_folder_edit, 2, 1)
        settings_layout.addWidget(self.output_folder_button, 2, 2)
        self.report_path_label = self._label()
        self.report_path_edit = QtWidgets.QLineEdit()
        self.report_path_edit.setObjectName("batchReportPathEdit")
        self.report_path_edit.setReadOnly(True)
        settings_layout.addWidget(self.report_path_label, 3, 0)
        settings_layout.addWidget(self.report_path_edit, 3, 1, 1, 2)
        settings_layout.setColumnStretch(1, 1)
        body_layout.addWidget(settings)
        queue_header = QtWidgets.QHBoxLayout()
        self.queue_title = QtWidgets.QLabel()
        self.queue_title.setObjectName("batchSectionTitle")
        queue_header.addWidget(self.queue_title)
        queue_header.addStretch(1)
        self.queue_hint = QtWidgets.QLabel()
        self.queue_hint.setObjectName("batchQueueHint")
        queue_header.addWidget(self.queue_hint)
        body_layout.addLayout(queue_header)
        self.task_table = QtWidgets.QTableWidget(0, 5)
        self.task_table.setObjectName("batchTaskTable")
        self.task_table.verticalHeader().setVisible(False)
        self.task_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.task_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.task_table.setAlternatingRowColors(True)
        self.task_table.setMinimumHeight(230)
        self.task_table.setFocusPolicy(QtCore.Qt.NoFocus)
        header_view = self.task_table.horizontalHeader()
        header_view.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        header_view.setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        header_view.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeToContents)
        header_view.setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeToContents)
        header_view.setSectionResizeMode(4, QtWidgets.QHeaderView.Stretch)
        body_layout.addWidget(self.task_table, 1)
        action_bar = QtWidgets.QHBoxLayout()
        self.scan_button = self._action()
        self.scan_button.clicked.connect(self._scan_folder)
        self.run_button = self._action()
        self.run_button.clicked.connect(self._run_batch)
        self.cancel_button = self._action()
        self.cancel_button.clicked.connect(self._cancel_batch)
        action_bar.addWidget(self.scan_button)
        action_bar.addStretch(1)
        action_bar.addWidget(self.cancel_button)
        action_bar.addWidget(self.run_button)
        body_layout.addLayout(action_bar)
        self.status_label = QtWidgets.QLabel()
        self.status_label.setObjectName("batchStatusLabel")
        self.status_label.setWordWrap(True)
        body_layout.addWidget(self.status_label)
        root.addWidget(body, 1)
        self.setCentralWidget(central)
        self.setStyleSheet(self._style_sheet())

    @staticmethod
    def _label() -> QtWidgets.QLabel:
        label = QtWidgets.QLabel()
        label.setObjectName("batchFieldLabel")
        return label

    @staticmethod
    def _action() -> QtWidgets.QPushButton:
        button = QtWidgets.QPushButton()
        button.setMinimumHeight(30)
        return button

    @staticmethod
    def _style_sheet() -> str:
        return """
            QMainWindow, QWidget#batchCentralWidget { background: #14181b; color: #e8eef0; }
            QFrame#batchHeader { background: #1b2124; border-bottom: 1px solid #303b41; }
            QLabel#batchTitle { color: #eef5f7; font-size: 19px; font-weight: 700; }
            QLabel#batchSubtitle, QLabel#batchQueueHint, QLabel#batchLanguageLabel {
                color: #91a0a7; font-size: 11px;
            }
            QComboBox#batchLanguageCombo {
                min-width: 88px; min-height: 28px; padding: 4px 8px;
                color: #e8eef0; background: #151a1d; border: 1px solid #46545b;
                border-radius: 5px;
            }
            QLabel#batchShellBadge {
                color: #bfe6c6; background: #203526; border: 1px solid #4a7b53;
                border-radius: 5px; padding: 7px 12px; font-size: 10px; font-weight: 700;
                letter-spacing: 1px;
            }
            QFrame#batchSettings {
                background: #1b2124; border: 1px solid #303b41; border-radius: 7px;
            }
            QLabel#batchFieldLabel { color: #b9c7cc; font-size: 11px; font-weight: 650; }
            QLabel#batchSectionTitle { color: #dce6e9; font-size: 15px; font-weight: 700; }
            QLineEdit, QComboBox {
                min-height: 30px; padding: 4px 8px; color: #e8eef0;
                background: #151a1d; border: 1px solid #3a484f; border-radius: 5px;
            }
            QLineEdit:focus, QComboBox:focus { border-color: #65b8e8; }
            QPushButton {
                min-height: 30px; padding: 5px 12px; color: #d6e1e4;
                background: #253238; border: 1px solid #46606a; border-radius: 5px;
            }
            QPushButton:disabled { color: #68757b; background: #1a2022; border-color: #2a3438; }
            QTableWidget#batchTaskTable {
                gridline-color: #2b373c; color: #d6e1e4; background: #151a1d;
                alternate-background-color: #192024; border: 1px solid #35434a;
                border-radius: 5px;
            }
            QTableWidget#batchTaskTable::item { padding: 6px 8px; }
            QHeaderView::section {
                color: #9eb0b7; background: #20282c; border: 0;
                border-bottom: 1px solid #35434a; padding: 7px 8px; font-weight: 700;
            }
            QLabel#batchStatusLabel {
                color: #c8d9de; background: #202c31; border: 1px solid #3b5660;
                border-radius: 5px; padding: 8px 10px;
            }
        """

    def _on_language_changed(self, index: int) -> None:
        """Apply the selected language."""
        language = self.language_combo.itemData(index)
        if language in _LANGUAGES:
            self._language = str(language)
            self._apply_language()

    def _apply_language(self) -> None:
        """Refresh visible labels for the active language."""
        text = _TEXT[self._language]
        self.setWindowTitle(str(text["title"]))
        self.title_label.setText(str(text["title"]))
        self.subtitle_label.setText(str(text["subtitle"]))
        self.shell_badge.setText(str(text["shell_badge"]))
        self.language_label.setText(str(text["language"]))
        self.input_folder_label.setText(str(text["input_folder"]))
        self.input_folder_edit.setPlaceholderText(str(text["input_placeholder"]))
        self.target_label.setText(str(text["target"]))
        self.output_folder_label.setText(str(text["output_folder"]))
        self.output_folder_edit.setPlaceholderText(str(text["output_placeholder"]))
        self.report_path_label.setText(str(text["report_path"]))
        self.report_path_edit.setPlaceholderText(str(text["report_placeholder"]))
        self.input_folder_button.setText(str(text["browse"]))
        self.output_folder_button.setText(str(text["browse"]))
        self.refresh_targets_button.setText(str(text["refresh_targets"]))
        self.queue_title.setText(str(text["queue"]))
        self.queue_hint.setText(str(text["queue_hint"]))
        self.task_table.setHorizontalHeaderLabels(list(text["headers"]))
        self.scan_button.setText(str(text["scan"]))
        self.run_button.setText(str(text["run"]))
        self.cancel_button.setText(str(text["cancel"]))
        if not self._running:
            self.status_label.setText(str(text["status_ready"]))

    def _refresh_targets(self) -> None:
        """Refresh target roots from the current Maya scene."""
        try:
            from retarget_pro.maya_adapter.batch import scene_target_roots

            current = self.target_combo.currentText().strip()
            roots = scene_target_roots()
            self.target_combo.blockSignals(True)
            self.target_combo.clear()
            self.target_combo.addItem(_TEXT[self._language]["target_placeholder"])
            for root in roots:
                self.target_combo.addItem(root)
            self.target_combo.setCurrentText(current if current else (roots[0] if roots else ""))
            self.target_combo.blockSignals(False)
            self._update_action_state()
        except Exception as exc:
            self._show_error(exc)

    def _browse_input(self) -> None:
        directory = QtWidgets.QFileDialog.getExistingDirectory(
            self, self._TEXT[self._language]["input_folder"]
        )
        if directory:
            self.input_folder_edit.setText(directory)

    def _browse_output(self) -> None:
        directory = QtWidgets.QFileDialog.getExistingDirectory(
            self, self._TEXT[self._language]["output_folder"]
        )
        if directory:
            self.output_folder_edit.setText(directory)

    def _update_action_state(self, *_args: object) -> None:
        ready = bool(
            self.input_folder_edit.text().strip()
            and self.output_folder_edit.text().strip()
            and self.target_combo.currentText().strip()
            and self.task_table.rowCount()
        )
        self.run_button.setEnabled(ready and not self._running)
        self.scan_button.setEnabled(not self._running)
        self.cancel_button.setEnabled(self._running)

    def _scan_folder(self) -> None:
        """Discover supported inputs and build a real task table."""
        try:
            from retarget_pro.maya_adapter.batch import discover_inputs

            inputs = discover_inputs(self.input_folder_edit.text().strip())
            self.task_table.setRowCount(0)
            self._task_rows.clear()
            text = _TEXT[self._language]
            output_directory = Path(self.output_folder_edit.text().strip())
            self.report_path_edit.setText(str(output_directory / "retarget_batch_report.json"))
            for index, path in enumerate(inputs):
                row = self.task_table.rowCount()
                self.task_table.insertRow(row)
                task_id = "task_{:04d}".format(index + 1)
                self._task_rows[task_id] = row
                values = (
                    str(path),
                    str(output_directory / (path.stem + "_retargeted.fbx")),
                    text["waiting"],
                    "--",
                    text["no_diagnostic"],
                )
                for column, value in enumerate(values):
                    item = QtWidgets.QTableWidgetItem(str(value))
                    item.setData(QtCore.Qt.UserRole, task_id)
                    self.task_table.setItem(row, column, item)
            if not inputs:
                self.status_label.setText(str(text["status_no_inputs"]))
            else:
                self.status_label.setText(str(text["status_scanned"]).format(count=len(inputs)))
            self._update_action_state()
        except Exception as exc:
            self._show_error(exc)

    def _cancel_batch(self) -> None:
        """Request cancellation of tasks that have not started."""
        self._cancel_requested = True
        self.status_label.setText(str(_TEXT[self._language]["status_cancel"]))

    def _progress(self, task_id: str, status: str) -> None:
        row = self._task_rows.get(task_id)
        if row is None:
            return
        text = _TEXT[self._language]
        labels = {
            "running": text["running"], "succeeded": text["succeeded"],
            "failed": text["failed"], "cancelled": text["cancelled"],
        }
        self.task_table.item(row, 2).setText(str(labels.get(status, status)))
        if status == "running":
            self.status_label.setText(str(text["status_running"]))
        QtWidgets.QApplication.processEvents()

    def _run_batch(self) -> None:
        """Run the Maya adapter on scanned inputs and update each row."""
        if self._running:
            return
        try:
            from retarget_pro.maya_adapter.batch import run_folder_batch

            if self.task_table.rowCount() == 0:
                self._scan_folder()
            if self.task_table.rowCount() == 0:
                return
            target_root = self.target_combo.currentText().strip()
            if not target_root:
                self.status_label.setText(str(_TEXT[self._language]["status_target"]))
                return
            self._running = True
            self._cancel_requested = False
            self._update_action_state()
            result = run_folder_batch(
                self.input_folder_edit.text().strip(),
                self.output_folder_edit.text().strip(),
                target_root,
                cancel_requested=lambda: self._cancel_requested,
                progress_callback=self._progress,
            )
            text = _TEXT[self._language]
            for item in result.items:
                row = self._task_rows.get(item.task_id)
                if row is None:
                    continue
                self.task_table.item(row, 1).setText(item.output_path or "--")
                status_labels = {
                    "succeeded": text["succeeded"],
                    "failed": text["failed"],
                    "cancelled": text["cancelled"],
                }
                self.task_table.item(row, 2).setText(
                    str(status_labels.get(item.status, item.status))
                )
                self.task_table.item(row, 3).setText("{:.2f}s".format(item.elapsed_seconds))
                self.task_table.item(row, 4).setText(
                    self._format_diagnostic(item.diagnostics[0])
                    if item.diagnostics
                    else text["no_diagnostic"]
                )
            counts = result.to_dict()["counts"]
            self.status_label.setText(str(text["status_done"]).format(**counts))
            report_path = Path(self.report_path_edit.text().strip())
            report_path.parent.mkdir(parents=True, exist_ok=True)
            from retarget_pro.maya_adapter.batch import build_batch_report

            build_batch_report(result).write_json(report_path)
            self.status_label.setText(
                "{} {}".format(
                    self.status_label.text(),
                    str(text["status_report"]).format(path=str(report_path)),
                )
            )
        except Exception as exc:
            self._show_error(exc)
        finally:
            self._running = False
            self._update_action_state()

    def _show_error(self, exc: Exception) -> None:
        """Show one translated adapter error without raising from a Qt slot."""
        diagnostic = getattr(exc, "diagnostic", None)
        reason = self._format_diagnostic(diagnostic) if diagnostic is not None else str(exc)
        self.status_label.setText(str(_TEXT[self._language]["status_error"]).format(reason=reason))

    @staticmethod
    def _format_diagnostic(diagnostic: object) -> str:
        """Format a stable diagnostic with its underlying Maya reason when available."""
        code = str(getattr(diagnostic, "code", "BATCH_ITEM_FAILED"))
        message = str(getattr(diagnostic, "message", diagnostic))
        details = getattr(diagnostic, "details", {}) or {}
        reason = details.get("reason") if isinstance(details, dict) else None
        if reason:
            return "{}: {} ({})".format(code, message, reason)
        return "{}: {}".format(code, message)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """Request pending cancellation and clear the singleton."""
        global _WINDOW
        self._cancel_requested = True
        if _WINDOW is self:
            _WINDOW = None
        super().closeEvent(event)


def _find_existing_windows() -> list[BatchFolderWindow]:
    """Return live batch windows, including instances from a reloaded module."""
    return [
        widget
        for widget in QtWidgets.QApplication.topLevelWidgets()
        if widget.objectName() == BATCH_WINDOW_OBJECT_NAME
    ]


def launch_batch_window() -> BatchFolderWindow:
    """Open or raise the independent batch window singleton."""
    global _WINDOW
    windows = _find_existing_windows()
    if windows:
        _WINDOW = windows[0]
        for duplicate in windows[1:]:
            duplicate.close()
        _WINDOW.show()
        _WINDOW.raise_()
        _WINDOW.activateWindow()
        return _WINDOW
    _WINDOW = BatchFolderWindow()
    _WINDOW.show()
    _WINDOW.raise_()
    _WINDOW.activateWindow()
    return _WINDOW
