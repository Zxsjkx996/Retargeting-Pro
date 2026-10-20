"""Maya Shelf installation for the Retarget Pro entry point."""

from __future__ import annotations

from dataclasses import dataclass

import maya.cmds as cmds

from retarget_pro.core.types import Diagnostic


DISPLAY_NAME = "Retarget Pro"
DEFAULT_SHELF_NAME = "RetargetProShelf"
BUTTON_LABEL = DISPLAY_NAME
BUTTON_ANNOTATION = "Open Retarget Pro"
RUNTIME_COMMAND_NAME = "RetargetProLaunch"
PYTHON_ENTRY_COMMAND = '__import__("retarget_pro").launch()'
BUTTON_COMMAND = RUNTIME_COMMAND_NAME + ";"
BATCH_BUTTON_LABEL = "Retarget Pro Batch"
BATCH_BUTTON_ANNOTATION = "Open Retarget Pro Batch"
BATCH_RUNTIME_COMMAND_NAME = "RetargetProBatchLaunch"
BATCH_PYTHON_ENTRY_COMMAND = '__import__("retarget_pro").launch_batch_window()'
BATCH_BUTTON_COMMAND = BATCH_RUNTIME_COMMAND_NAME + ";"


class ShelfInstallError(RuntimeError):
    """Raised when Maya cannot create or update the Retarget Pro Shelf button."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


@dataclass(frozen=True)
class ShelfInstallResult:
    """Pure summary of one Shelf installation or update."""

    shelf_name: str
    button_name: str
    created: bool
    preferences_saved: bool
    batch_button_name: str = ""

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible installation summary."""
        return {
            "shelf_name": self.shelf_name,
            "button_name": self.button_name,
            "created": self.created,
            "preferences_saved": self.preferences_saved,
            "batch_button_name": self.batch_button_name,
        }


def _error(code: str, message: str, details: dict[str, object] | None = None) -> ShelfInstallError:
    return ShelfInstallError(Diagnostic.blocking(code, message, details or {}))


def _validate_shelf_name(shelf_name: str) -> str:
    if not isinstance(shelf_name, str) or not shelf_name.strip():
        raise _error("SHELF_NAME_INVALID", "Shelf name must be a non-empty string.")
    return shelf_name.strip()


def _shelf_exists(shelf_name: str) -> bool:
    try:
        return bool(cmds.shelfLayout(shelf_name, query=True, exists=True))
    except (RuntimeError, TypeError, AttributeError):
        return False


def _set_shelf_label(shelf_name: str) -> None:
    """Set the visible tab label through the parent tab layout."""
    try:
        cmds.tabLayout("ShelfLayout", edit=True, tabLabel=(shelf_name, DISPLAY_NAME))
    except (RuntimeError, TypeError, AttributeError):
        # Shelf creation remains usable in stripped-down or standalone Maya sessions.
        pass


def _ensure_shelf(shelf_name: str) -> tuple[str, bool]:
    if _shelf_exists(shelf_name):
        _set_shelf_label(shelf_name)
        return shelf_name, False
    try:
        created = cmds.shelfLayout(shelf_name, parent="ShelfLayout")
        _set_shelf_label(str(created))
    except Exception as exc:
        raise _error(
            "SHELF_CREATE_FAILED",
            "Maya could not create the Retarget Pro Shelf.",
            {"shelf_name": shelf_name, "reason": str(exc)},
        ) from exc
    return str(created), True


def _button_annotation(button: str) -> str:
    try:
        return str(cmds.shelfButton(button, query=True, annotation=True) or "")
    except (RuntimeError, TypeError, AttributeError):
        return ""


def _find_buttons(shelf_name: str, annotation: str) -> list[str]:
    try:
        children = cmds.shelfLayout(shelf_name, query=True, childArray=True) or []
    except Exception as exc:
        raise _error(
            "SHELF_QUERY_FAILED",
            "Maya could not inspect the Retarget Pro Shelf.",
            {"shelf_name": shelf_name, "reason": str(exc)},
        ) from exc
    matches: list[str] = []
    for child in children:
        if _button_annotation(str(child)) == annotation:
            matches.append(str(child))
    return matches


def _find_button(shelf_name: str, annotation: str = BUTTON_ANNOTATION) -> str | None:
    """Return the first matching button for compatibility with existing callers."""
    matches = _find_buttons(shelf_name, annotation)
    return matches[0] if matches else None


def _button_kwargs(
    label: str = BUTTON_LABEL,
    annotation: str = BUTTON_ANNOTATION,
    command: str = BUTTON_COMMAND,
) -> dict[str, object]:
    return {
        "label": label,
        "annotation": annotation,
        # Use a MEL runtime-command invocation; this is the reliable Shelf path
        # for dispatching Python entry points in the supported Maya session.
        "command": command,
        "sourceType": "mel",
        "visible": True,
        "manage": True,
        "style": "iconAndTextHorizontal",
        "image1": "mayaPlaceholder.png",
        "imageOverlayLabel": "RP",
        "width": 136,
        "height": 34,
    }


def _ensure_runtime_command(
    runtime_command_name: str = RUNTIME_COMMAND_NAME,
    python_entry_command: str = PYTHON_ENTRY_COMMAND,
    annotation: str = BUTTON_ANNOTATION,
) -> None:
    """Create or update one Maya runtime command used by a Shelf button."""
    try:
        exists = bool(cmds.runTimeCommand(runtime_command_name, query=True, exists=True))
        flags = {
            "command": python_entry_command,
            "commandLanguage": "python",
            "annotation": annotation,
            "category": DISPLAY_NAME,
        }
        if exists:
            cmds.runTimeCommand(runtime_command_name, edit=True, **flags)
        else:
            cmds.runTimeCommand(runtime_command_name, **flags)
    except Exception as exc:
        raise _error(
            "SHELF_RUNTIME_COMMAND_FAILED",
            "Maya could not create or update the Retarget Pro runtime command.",
            {"command": runtime_command_name, "reason": str(exc)},
        ) from exc


def _register_shelf_preference(shelf_name: str) -> None:
    """Register a custom shelf in Maya's startup optionVars if needed."""
    try:
        shelf_count = int(cmds.optionVar(query="numShelves") or 0)
    except Exception:
        shelf_count = 0

    for index in range(1, shelf_count + 1):
        name_key = "shelfName{}".format(index)
        try:
            if cmds.optionVar(exists=name_key) and cmds.optionVar(query=name_key) == shelf_name:
                return
        except Exception:
            continue

    index = shelf_count + 1
    cmds.optionVar(category="Shelves", intValue=("numShelves", index))
    cmds.optionVar(category="Shelves", stringValue=("shelfName{}".format(index), shelf_name))
    cmds.optionVar(
        category="Shelves",
        stringValue=("shelfFile{}".format(index), "shelf_{}".format(shelf_name)),
    )
    cmds.optionVar(category="Shelves", stringValue=("shelfAlign{}".format(index), "left"))
    cmds.optionVar(category="Shelves", intValue=("shelfLoad{}".format(index), 1))


def _save_shelf(shelf_name: str) -> bool:
    """Write the shelf file and Maya preference metadata when supported."""
    try:
        _register_shelf_preference(shelf_name)
        shelf_dir = str(cmds.internalVar(userShelfDir=True))
        shelf_path = shelf_dir.rstrip("/\\") + "/shelf_{}".format(shelf_name)
        cmds.saveShelf(shelf_name, shelf_path)
        # SavePreferences is a Maya runtime command, not a cmds.savePrefs call.
        cmds.SavePreferences()
        return True
    except Exception:
        # Standalone Maya sessions have no preference UI; the in-memory shelf is
        # still valid and the GUI path will persist it through saveShelf.
        return False


def install_to_shelf(shelf_name: str = DEFAULT_SHELF_NAME) -> ShelfInstallResult:
    """Create or update the single-file and batch Retarget Pro Shelf buttons."""
    target_shelf = _validate_shelf_name(shelf_name)
    _ensure_runtime_command()
    _ensure_runtime_command(
        BATCH_RUNTIME_COMMAND_NAME,
        BATCH_PYTHON_ENTRY_COMMAND,
        BATCH_BUTTON_ANNOTATION,
    )
    target_shelf, _shelf_created = _ensure_shelf(target_shelf)
    button_names: list[str] = []
    created_any = False
    button_specs = (
        (BUTTON_LABEL, BUTTON_ANNOTATION, BUTTON_COMMAND),
        (BATCH_BUTTON_LABEL, BATCH_BUTTON_ANNOTATION, BATCH_BUTTON_COMMAND),
    )
    try:
        for label, annotation, command in button_specs:
            matches = _find_buttons(target_shelf, annotation)
            existing_button = matches[0] if matches else None
            for duplicate in matches[1:]:
                cmds.deleteUI(duplicate)
            if existing_button is None:
                button = cmds.shelfButton(
                    parent=target_shelf,
                    **_button_kwargs(label, annotation, command),
                )
                created_any = True
            else:
                button = cmds.shelfButton(
                    existing_button,
                    edit=True,
                    **_button_kwargs(label, annotation, command),
                )
            button_names.append(str(button))
    except Exception as exc:
        raise _error(
            "SHELF_BUTTON_FAILED",
            "Maya could not create or update the Retarget Pro Shelf buttons.",
            {"shelf_name": target_shelf, "reason": str(exc)},
        ) from exc

    preferences_saved = _save_shelf(target_shelf)
    return ShelfInstallResult(
        shelf_name=target_shelf,
        button_name=button_names[0],
        created=created_any,
        preferences_saved=preferences_saved,
        batch_button_name=button_names[1],
    )
