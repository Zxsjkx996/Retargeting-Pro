"""Maya integration checks for the V2-14 batch workflow window."""

from __future__ import annotations

import importlib
from pathlib import Path

import maya.cmds as cmds
import pytest

IS_BATCH = bool(cmds.about(batch=True))
if not IS_BATCH:
    from retarget_pro.ui import batch_window  # noqa: E402


def test_batch_shell_source_declares_only_presentation_controls() -> None:
    source = (Path(__file__).resolve().parents[2] / "retarget_pro" / "ui" / "batch_window.py").read_text(
        encoding="utf-8"
    )
    assert "run_folder_batch" in source
    assert "maya_adapter.batch" in source
    assert "BATCH_WINDOW_OBJECT_NAME" in source
    assert "_on_language_changed" in source
    assert "if self._running:" in source


def _close_shell() -> None:
    for widget in batch_window._find_existing_windows():
        widget.close()


@pytest.mark.skipif(IS_BATCH, reason="GUI controls require a running Maya Qt application.")
def test_batch_window_has_expected_controls_and_independent_actions() -> None:
    _close_shell()
    window = batch_window.launch_batch_window()

    assert window.objectName() == batch_window.BATCH_WINDOW_OBJECT_NAME
    assert window.input_folder_edit.objectName() == "batchInputFolderEdit"
    assert window.output_folder_edit.objectName() == "batchOutputFolderEdit"
    assert window.task_table.rowCount() == 0
    assert window.task_table.columnCount() == 5
    assert window.scan_button.isEnabled() is True
    assert window.run_button.isEnabled() is False
    assert window.cancel_button.isEnabled() is False
    assert window.status_label.text().startswith("选择输入")
    assert cmds.file(query=True, sceneName=True) == ""

    window.language_combo.setCurrentIndex(0)
    assert window.title_label.text() == "批量重定向"
    assert window.task_table.horizontalHeaderItem(0).text() == "输入"
    window.language_combo.setCurrentIndex(1)
    assert window.title_label.text() == "Batch Retarget"
    assert window.task_table.horizontalHeaderItem(0).text() == "Input"
    assert window.status_label.text().startswith("Choose input")


@pytest.mark.skipif(IS_BATCH, reason="GUI controls require a running Maya Qt application.")
def test_main_and_batch_windows_can_be_open_at_the_same_time() -> None:
    from retarget_pro.ui import main_window

    _close_shell()
    for widget in main_window._find_existing_windows():
        widget.close()
    single = main_window.launch()
    batch = batch_window.launch_batch_window()
    assert single.objectName() == main_window.WINDOW_OBJECT_NAME
    assert batch.objectName() == batch_window.BATCH_WINDOW_OBJECT_NAME
    assert single is not batch
    assert single.isVisible() is True
    assert batch.isVisible() is True
    assert single.simplify_root_motion_checkbox.isChecked() is False
    assert single.simplification_profile_combo.currentData() == "baseline"
    single.language_combo.setCurrentIndex(1)
    assert single.simplify_root_motion_checkbox.text() == "Simplify Root Motion curve"
    single.language_combo.setCurrentIndex(0)
    assert single.simplify_root_motion_checkbox.text() == "简化 Root Motion 曲线"
    batch.close()
    single.close()


@pytest.mark.skipif(IS_BATCH, reason="GUI controls require a running Maya Qt application.")
def test_batch_shell_reuses_singleton_after_module_reload_and_cleans_up() -> None:
    _close_shell()
    first = batch_window.launch_batch_window()
    reloaded = importlib.reload(batch_window)
    second = reloaded.launch_batch_window()

    assert first is second
    assert len(reloaded._find_existing_windows()) == 1
    second.close()
    assert reloaded._find_existing_windows() == []
    assert reloaded._WINDOW is None
