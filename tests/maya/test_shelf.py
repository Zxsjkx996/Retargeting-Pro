"""Maya integration checks for the Retarget Pro Shelf adapter."""

from __future__ import annotations

from pathlib import Path

import maya.cmds as cmds
import pytest

from retarget_pro.maya_adapter import shelf


def test_shelf_entry_contract_is_stable() -> None:
    source = (
        Path(__file__).resolve().parents[2]
        / "retarget_pro"
        / "maya_adapter"
        / "shelf.py"
    ).read_text(encoding="utf-8")
    assert shelf.DISPLAY_NAME == "Retarget Pro"
    assert shelf.DEFAULT_SHELF_NAME == "RetargetProShelf"
    assert shelf.PYTHON_ENTRY_COMMAND == '__import__("retarget_pro").launch()'
    assert shelf.BUTTON_COMMAND == "RetargetProLaunch;"
    assert shelf.RUNTIME_COMMAND_NAME == "RetargetProLaunch"
    assert shelf.BATCH_BUTTON_LABEL == "Retarget Pro Batch"
    assert shelf.BATCH_BUTTON_ANNOTATION == "Open Retarget Pro Batch"
    assert shelf.BATCH_PYTHON_ENTRY_COMMAND == '__import__("retarget_pro").launch_batch_window()'
    assert shelf.BATCH_BUTTON_COMMAND == "RetargetProBatchLaunch;"
    assert shelf.BATCH_RUNTIME_COMMAND_NAME == "RetargetProBatchLaunch"
    assert shelf._button_kwargs()["command"] == shelf.BUTTON_COMMAND
    assert shelf._button_kwargs(
        shelf.BATCH_BUTTON_LABEL,
        shelf.BATCH_BUTTON_ANNOTATION,
        shelf.BATCH_BUTTON_COMMAND,
    )["command"] == shelf.BATCH_BUTTON_COMMAND
    assert shelf._button_kwargs()["sourceType"] == "mel"
    assert shelf._button_kwargs()["visible"] is True
    assert shelf._button_kwargs()["manage"] is True
    assert shelf._button_kwargs()["style"] == "iconAndTextHorizontal"
    assert shelf._button_kwargs()["width"] == 136
    assert shelf._button_kwargs()["height"] == 34
    assert "label=DISPLAY_NAME" not in source
    assert "tabLabel" in source
    assert "saveShelf" in source
    assert "SavePreferences" in source


@pytest.mark.skipif(
    bool(cmds.about(batch=True)),
    reason="Shelf controls require a GUI Maya session.",
)
def test_install_updates_single_and_batch_buttons_without_duplicates() -> None:
    first = shelf.install_to_shelf()
    second = shelf.install_to_shelf()

    assert first.shelf_name == shelf.DEFAULT_SHELF_NAME
    assert second.shelf_name == shelf.DEFAULT_SHELF_NAME
    assert first.button_name
    assert first.batch_button_name
    assert second.created is False
    children = cmds.shelfLayout(shelf.DEFAULT_SHELF_NAME, query=True, childArray=True) or []
    annotations = {
        shelf.BUTTON_ANNOTATION: shelf.BUTTON_COMMAND,
        shelf.BATCH_BUTTON_ANNOTATION: shelf.BATCH_BUTTON_COMMAND,
    }
    for annotation, expected_command in annotations.items():
        matching = [
            child
            for child in children
            if cmds.shelfButton(child, query=True, annotation=True) == annotation
        ]
        assert len(matching) == 1
        assert cmds.shelfButton(matching[0], query=True, command=True) == expected_command
        assert cmds.shelfButton(matching[0], query=True, sourceType=True) == "mel"
        assert cmds.shelfButton(matching[0], query=True, visible=True) is True

    assert cmds.runTimeCommand(
        shelf.RUNTIME_COMMAND_NAME, query=True, command=True
    ) == shelf.PYTHON_ENTRY_COMMAND
    assert cmds.runTimeCommand(
        shelf.BATCH_RUNTIME_COMMAND_NAME, query=True, command=True
    ) == shelf.BATCH_PYTHON_ENTRY_COMMAND
