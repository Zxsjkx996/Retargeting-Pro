"""Ordinary-Python tests for the Maya-lazy command-line boundary."""

from retarget_pro.cli import build_parser


def test_cli_parser_supports_inspect_json() -> None:
    args = build_parser().parse_args(["--json", "inspect", "--scene", "demo.ma"])

    assert args.command == "inspect"
    assert args.json is True
    assert str(args.scene) == "demo.ma"


def test_cli_parser_supports_headless_retarget_options() -> None:
    args = build_parser().parse_args(
        [
            "retarget",
            "--source",
            "source:hips",
            "--target",
            "target:hips",
            "--start",
            "1",
            "--end",
            "120",
            "--in-place",
            "--bake",
            "--replace-existing",
            "--export",
            "out.fbx",
        ]
    )

    assert args.command == "retarget"
    assert args.source == "source:hips"
    assert args.target == "target:hips"
    assert args.start == 1
    assert args.end == 120
    assert args.in_place is True
    assert args.bake is True
    assert args.replace_existing is True
    assert str(args.export) == "out.fbx"


def test_cli_parser_accepts_json_after_the_subcommand() -> None:
    args = build_parser().parse_args(["inspect", "--json"])

    assert args.json is True
