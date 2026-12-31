#!/usr/bin/env python3
"""Validate EFIS checklist JSON files against checklist.proto and house style.

Pinned upstream schema reference:
  rdamazio/efis-editor @ 995a2efb9dcfc2250d037cdc45611431835d43aa
  (src/model/proto/checklist.proto)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHECKLISTS_ROOT = REPO_ROOT / "checklists"

# Pre-existing upstream / early checklists retained in the repo that predate
# the Flying Particles house style. They are still validated against the full
# efis-editor Protobuf JSON schema and no-spaces path rule.
LEGACY_HOUSE_STYLE_EXEMPT: frozenset[str] = frozenset(
    {
        "Cessna/172M/C172MN-Alex.json",
        "Cessna/172M/C172MN-Allan.json",
        "Cessna/182P/C182P-SQ2.json",
        "General/Prepare.json",
    }
)

TOP_LEVEL_KEYS = frozenset({"metadata", "groups"})
METADATA_KEYS = frozenset(
    {
        "name",
        "defaultGroupIndex",
        "defaultChecklistIndex",
        "makeAndModel",
        "aircraftInfo",
        "manufacturerInfo",
        "copyrightInfo",
        "modifiedTime",
    }
)
GROUP_KEYS = frozenset({"title", "checklists", "category"})
GROUP_CATEGORIES = frozenset({"unknown", "normal", "abnormal", "emergency"})
HOUSE_GROUP_CATEGORIES = frozenset({"normal", "abnormal", "emergency"})

CHECKLIST_KEYS = frozenset({"title", "items", "completionAction"})
COMPLETION_ACTIONS = frozenset(
    {
        "ACTION_DO_NOTHING",
        "ACTION_GO_TO_NEXT_CHECKLIST",
        "ACTION_OPEN_FLIGHT_PLAN",
        "ACTION_CLOSE_FLIGHT_PLAN",
        "ACTION_OPEN_TAXI_CHART",
        "ACTION_OPEN_MAP",
    }
)

ITEM_KEYS = frozenset({"prompt", "expectation", "type", "indent", "centered"})
ITEM_TYPES = frozenset(
    {
        "ITEM_CHALLENGE",
        "ITEM_CHALLENGE_RESPONSE",
        "ITEM_TITLE",
        "ITEM_PLAINTEXT",
        "ITEM_WARNING",
        "ITEM_CAUTION",
        "ITEM_NOTE",
        "ITEM_SPACE",
    }
)
CHECK_ITEM_TYPES = frozenset({"ITEM_CHALLENGE", "ITEM_CHALLENGE_RESPONSE"})


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _unknown_keys(obj: dict[str, Any], allowed: frozenset[str]) -> list[str]:
    return sorted(set(obj.keys()) - allowed)


def _items_after_title(
    items: list[dict[str, Any]], needle: str
) -> list[dict[str, Any]] | None:
    needle_low = needle.lower()
    for idx, it in enumerate(items):
        if (
            it.get("type") == "ITEM_TITLE"
            and needle_low in str(it.get("prompt", "")).lower()
        ):
            return items[idx + 1 :]
    return None


def _matches_expectation_token(exp_val: str, needle: str) -> bool:
    exp_low = exp_val.lower()
    match = re.search(rf"\b{re.escape(needle.lower())}\b", exp_low)
    if not match:
        return False
    prefix = exp_low[: match.start()]
    return re.search(r"\b(?:not|no|never)\s+$", prefix) is None


def _has_check_item(
    items: list[dict[str, Any]],
    prompt_needle: str,
    expectation_needle: str | None = None,
    *,
    exact_prompt: bool = False,
    allowed_types: frozenset[str] = CHECK_ITEM_TYPES,
) -> bool:
    p_low = prompt_needle.lower()
    for it in items:
        if it.get("type") not in allowed_types:
            continue
        prompt_val = str(it.get("prompt", "")).strip().lower()
        matched_prompt = (prompt_val == p_low) if exact_prompt else (p_low in prompt_val)
        if not matched_prompt:
            continue
        if expectation_needle is None:
            return True
        exp_val = str(it.get("expectation", "")).strip()
        if _matches_expectation_token(exp_val, expectation_needle):
            return True
    return False


def _validate_house_style(rel: str, data: dict[str, Any]) -> list[str]:
    errors: list[str] = []

    meta = data.get("metadata", {})
    if isinstance(meta, dict):
        for req_meta in ("makeAndModel", "aircraftInfo", "manufacturerInfo"):
            if not _is_nonempty_str(meta.get(req_meta)):
                errors.append(
                    f"{rel}: metadata.{req_meta} is required for house-style checklists"
                )

    groups = data.get("groups", [])
    if not isinstance(groups, list):
        return errors

    for g_idx, group in enumerate(groups):
        if not isinstance(group, dict):
            continue
        cat = group.get("category")
        if cat not in HOUSE_GROUP_CATEGORIES:
            errors.append(
                f"{rel}: groups[{g_idx}] ('{group.get('title')}') must set lowercase "
                f"ForeFlight category in {sorted(HOUSE_GROUP_CATEGORIES)}, got {cat!r}"
            )

    checklists_by_title: dict[str, list[dict[str, Any]]] = {}
    for group in groups:
        if not isinstance(group, dict):
            continue
        for cl in group.get("checklists", []):
            if isinstance(cl, dict) and isinstance(cl.get("title"), str):
                title = cl["title"]
                if title in checklists_by_title:
                    errors.append(
                        f"{rel}: duplicate checklist title {title!r} across checklist file"
                    )
                items = cl.get("items")
                if isinstance(items, list):
                    valid_items = [it for it in items if isinstance(it, dict)]
                    if title not in checklists_by_title:
                        checklists_by_title[title] = valid_items
                    for i_idx, it in enumerate(valid_items):
                        if it.get("type") == "ITEM_CHALLENGE_RESPONSE" and not _is_nonempty_str(
                            it.get("expectation")
                        ):
                            errors.append(
                                f"{rel}: '{title}'.items[{i_idx}] "
                                f"('{it.get('prompt')}'): ITEM_CHALLENGE_RESPONSE requires a "
                                "non-empty 'expectation' in house style (use ITEM_CHALLENGE or ITEM_PLAINTEXT otherwise)"
                            )

    # 1. Before Starting ("Before Starting Engine" or "Before Starting")
    if (
        "Before Starting Engine" in checklists_by_title
        and "Before Starting" in checklists_by_title
    ):
        errors.append(
            f"{rel}: duplicate Before Starting checklists ('Before Starting Engine' and 'Before Starting' both present)"
        )
    bs_items = checklists_by_title.get("Before Starting Engine")
    if bs_items is None:
        bs_items = checklists_by_title.get("Before Starting")
    if bs_items is None:
        errors.append(
            f"{rel}: missing 'Before Starting Engine' (or 'Before Starting') checklist"
        )
    else:
        if not _has_check_item(bs_items, "Preflight Inspection", "COMPLETE"):
            errors.append(
                f"{rel}: Before Starting missing 'Preflight Inspection: COMPLETE' check item"
            )
        if not _has_check_item(bs_items, "Passenger Briefing", "COMPLETE"):
            errors.append(
                f"{rel}: Before Starting missing 'Passenger Briefing: COMPLETE' check item"
            )
        ff_items = _items_after_title(bs_items, "Foreflight & Recorders")
        if ff_items is None:
            errors.append(
                f"{rel}: Before Starting missing 'Foreflight & Recorders' section title"
            )
        else:
            expected_recorders = (
                ("Sentry", "CHECK"),
                ("Foreflight Devices", "CONNECTED"),
                ("Foreflight Track Recording", "ON"),
                ("Audio Recorder", "ON"),
                ("GoPro Recorder", "MOUNTED"),
            )
            for req_prompt, req_exp in expected_recorders:
                if not _has_check_item(ff_items, req_prompt, req_exp):
                    errors.append(
                        f"{rel}: Before Starting Foreflight & Recorders missing '{req_prompt}: {req_exp}' check item"
                    )

    # 2. Before Taxi
    bt_items = checklists_by_title.get("Before Taxi")
    if bt_items is None:
        errors.append(f"{rel}: missing 'Before Taxi' checklist")
    elif not _has_check_item(bt_items, "Headset ANR", "ON"):
        errors.append(f"{rel}: Before Taxi missing 'Headset ANR: ON' check item")

    # 3. Before Takeoff (+ optional Clear for Takeoff)
    bto_items = checklists_by_title.get("Before Takeoff")
    if bto_items is None:
        errors.append(f"{rel}: missing 'Before Takeoff' checklist")
    else:
        combined_to = list(bto_items) + checklists_by_title.get("Clear for Takeoff", [])
        if not _has_check_item(combined_to, "Sentry", "TRAFFIC"):
            errors.append(
                f"{rel}: Before Takeoff missing 'Sentry: CONFIRM TRAFFIC' check item"
            )
        for req_prompt in ("Navigation", "Frequencies"):
            if not _has_check_item(combined_to, req_prompt, "SET"):
                errors.append(
                    f"{rel}: Before Takeoff missing '{req_prompt}: SET' check item"
                )
        if not _has_check_item(combined_to, "Tower", "CONTACT"):
            errors.append(
                f"{rel}: Before Takeoff missing 'Tower: CONTACT' check item"
            )
        has_useful_speeds = any(
            it.get("type") in {"ITEM_TITLE", "ITEM_PLAINTEXT"}
            and "useful speeds to remember" in str(it.get("prompt", "")).lower()
            for it in bto_items
        )
        if not has_useful_speeds:
            errors.append(
                f"{rel}: Before Takeoff missing 'USEFUL SPEEDS TO REMEMBER' block"
            )
        if not _has_check_item(combined_to, "GoPro Recording", "ON"):
            errors.append(
                f"{rel}: missing 'GoPro Recording: ON' check item in Before Takeoff / Clear for Takeoff"
            )

    # 4. Before Landing (GUMPS as ITEM_CHALLENGE_RESPONSE items after GUMPS title)
    bl_items = checklists_by_title.get("Before Landing")
    if bl_items is None:
        errors.append(f"{rel}: missing 'Before Landing' checklist")
    else:
        gumps_items = _items_after_title(bl_items, "GUMPS")
        if gumps_items is None:
            errors.append(
                f"{rel}: Before Landing missing 'GUMPS CHECK' section title"
            )
        else:
            for gumps_item in (
                "Gas",
                "Undercarriage",
                "Mixture",
                "Propeller",
                "Seat Belts",
            ):
                if not _has_check_item(
                    gumps_items,
                    gumps_item,
                    exact_prompt=True,
                    allowed_types=frozenset({"ITEM_CHALLENGE_RESPONSE"}),
                ):
                    errors.append(
                        f"{rel}: Before Landing GUMPS item '{gumps_item}' must be an ITEM_CHALLENGE_RESPONSE check item after 'GUMPS CHECK'"
                    )

    # 5. After Landing (Recorders OFF)
    al_items = checklists_by_title.get("After Landing")
    if al_items is None:
        errors.append(f"{rel}: missing 'After Landing' checklist")
    else:
        if not _has_check_item(al_items, "GoPro Recording", "OFF"):
            errors.append(
                f"{rel}: After Landing missing 'GoPro Recording: OFF' check item"
            )
        if not _has_check_item(al_items, "Audio Recorder", "OFF"):
            errors.append(
                f"{rel}: After Landing missing 'Audio Recorder: OFF' check item"
            )

    # 6. Securing (Flight Plan CLOSE + PERSONAL ITEMS block)
    sec_items = checklists_by_title.get("Securing")
    if sec_items is None:
        errors.append(f"{rel}: missing 'Securing' checklist")
    else:
        if not _has_check_item(sec_items, "Flight Plan", "CLOSE"):
            errors.append(
                f"{rel}: Securing missing 'Flight Plan: CLOSE' check item"
            )
        personal_items = _items_after_title(sec_items, "PERSONAL ITEMS")
        if personal_items is None:
            errors.append(
                f"{rel}: Securing missing 'PERSONAL ITEMS' section title"
            )
        else:
            for personal_item in (
                "GoPro",
                "Audio Recorder",
                "SENTRY",
                "iPad",
                "Headset",
                "Kneepad",
                "Foggles",
            ):
                if not _has_check_item(personal_items, personal_item, "REMOVE"):
                    errors.append(
                        f"{rel}: Securing PERSONAL ITEMS missing '{personal_item}: REMOVE' check item"
                    )

    return errors


def validate_checklist(
    path: Path, checklists_root: Path, check_house_style: bool = True
) -> list[str]:
    """Validate a single checklist JSON file and return any error messages."""
    try:
        rel = path.resolve().relative_to(checklists_root.resolve()).as_posix()
        in_root = True
    except ValueError:
        rel = path.as_posix()
        in_root = False

    errors: list[str] = []

    if any(ch.isspace() for ch in rel):
        errors.append(
            f"{rel}: path must not contain spaces (GitHub converts spaces to dots in release assets)"
        )
    if path.suffix != ".json":
        errors.append(f"{rel}: checklist source file must have .json extension")
    if check_house_style and in_root and len(Path(rel).parts) != 3:
        errors.append(
            f"{rel}: path must follow checklists/<Make>/<Model>/<TAIL>.json layout"
        )

    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [*errors, f"{rel}: unable to read file: {exc}"]

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return [*errors, f"{rel}: invalid JSON: {exc}"]

    if not isinstance(data, dict):
        return [*errors, f"{rel}: top-level JSON value must be an object"]

    for uk in _unknown_keys(data, TOP_LEVEL_KEYS):
        errors.append(f"{rel}: unknown top-level field {uk!r}")

    meta = data.get("metadata")
    if not isinstance(meta, dict):
        errors.append(f"{rel}: 'metadata' object is required")
    else:
        for uk in _unknown_keys(meta, METADATA_KEYS):
            errors.append(f"{rel}: unknown metadata field {uk!r}")
        if not _is_nonempty_str(meta.get("name")):
            errors.append(f"{rel}: metadata.name must be a non-empty string")
        for str_key in (
            "makeAndModel",
            "aircraftInfo",
            "manufacturerInfo",
            "copyrightInfo",
        ):
            if str_key in meta and not isinstance(meta[str_key], str):
                errors.append(f"{rel}: metadata.{str_key} must be a string")
        for int_key in (
            "defaultGroupIndex",
            "defaultChecklistIndex",
            "modifiedTime",
        ):
            if int_key in meta and not _is_strict_int(meta[int_key]):
                errors.append(f"{rel}: metadata.{int_key} must be an integer")

    groups = data.get("groups")
    if not isinstance(groups, list) or len(groups) == 0:
        errors.append(f"{rel}: 'groups' must be a non-empty list")
        return errors

    for g_idx, group in enumerate(groups):
        g_ctx = f"{rel}: groups[{g_idx}]"
        if not isinstance(group, dict):
            errors.append(f"{g_ctx}: group must be an object")
            continue
        for uk in _unknown_keys(group, GROUP_KEYS):
            errors.append(f"{g_ctx}: unknown group field {uk!r}")
        if not _is_nonempty_str(group.get("title")):
            errors.append(f"{g_ctx}: group.title must be a non-empty string")
        if "category" in group and group["category"] not in GROUP_CATEGORIES:
            errors.append(
                f"{g_ctx}: invalid group.category {group['category']!r} "
                f"(expected one of {sorted(GROUP_CATEGORIES)})"
            )

        checklists = group.get("checklists")
        if not isinstance(checklists, list) or len(checklists) == 0:
            errors.append(f"{g_ctx}: group.checklists must be a non-empty list")
            continue

        for c_idx, cl in enumerate(checklists):
            c_ctx = f"{g_ctx}.checklists[{c_idx}] ('{cl.get('title') if isinstance(cl, dict) else '?'}')"
            if not isinstance(cl, dict):
                errors.append(f"{c_ctx}: checklist must be an object")
                continue
            for uk in _unknown_keys(cl, CHECKLIST_KEYS):
                errors.append(f"{c_ctx}: unknown checklist field {uk!r}")
            if not _is_nonempty_str(cl.get("title")):
                errors.append(f"{c_ctx}: checklist.title must be a non-empty string")
            if (
                "completionAction" in cl
                and cl["completionAction"] not in COMPLETION_ACTIONS
            ):
                errors.append(
                    f"{c_ctx}: invalid completionAction {cl['completionAction']!r}"
                )

            items = cl.get("items")
            if not isinstance(items, list) or len(items) == 0:
                errors.append(f"{c_ctx}: checklist.items must be a non-empty list")
                continue

            for i_idx, item in enumerate(items):
                i_ctx = f"{c_ctx}.items[{i_idx}]"
                if not isinstance(item, dict):
                    errors.append(f"{i_ctx}: item must be an object")
                    continue
                for uk in _unknown_keys(item, ITEM_KEYS):
                    errors.append(f"{i_ctx}: unknown item field {uk!r}")

                item_type = item.get("type")
                if item_type not in ITEM_TYPES:
                    errors.append(
                        f"{i_ctx}: invalid item.type {item_type!r} "
                        f"(expected one of {sorted(ITEM_TYPES)})"
                    )
                    continue

                if item_type == "ITEM_SPACE":
                    if "prompt" in item and not isinstance(item["prompt"], str):
                        errors.append(f"{i_ctx}: ITEM_SPACE prompt must be a string")
                else:
                    if not _is_nonempty_str(item.get("prompt")):
                        errors.append(
                            f"{i_ctx}: {item_type} requires a non-empty 'prompt'"
                        )

                if item_type == "ITEM_CHALLENGE_RESPONSE":
                    if "expectation" in item and not isinstance(
                        item["expectation"], str
                    ):
                        errors.append(
                            f"{i_ctx}: ITEM_CHALLENGE_RESPONSE 'expectation' must be a string"
                        )
                elif "expectation" in item and item["expectation"] != "":
                    errors.append(
                        f"{i_ctx}: 'expectation' is only valid on ITEM_CHALLENGE_RESPONSE (got {item_type})"
                    )

                if "indent" in item and (
                    not _is_strict_int(item["indent"]) or item["indent"] < 0
                ):
                    errors.append(f"{i_ctx}: item.indent must be a non-negative integer")
                if "centered" in item and not isinstance(item["centered"], bool):
                    errors.append(f"{i_ctx}: item.centered must be a boolean")

    if not errors and check_house_style:
        errors.extend(_validate_house_style(rel, data))

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate aviation-checklists JSON schema and house style."
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Specific checklist JSON file(s) to validate (defaults to all checklists/**/*.json).",
    )
    parser.add_argument(
        "--checklists-root",
        type=Path,
        default=DEFAULT_CHECKLISTS_ROOT,
        help="Root checklists directory (default: repo checklists/).",
    )
    parser.add_argument(
        "--no-house-style",
        action="store_true",
        help="Validate EFIS Protobuf JSON schema and path rules only.",
    )
    args = parser.parse_args(argv)

    root: Path = args.checklists_root.resolve()
    stray_errors: list[str] = []
    if args.paths:
        targets = [Path(p).resolve() for p in args.paths]
        explicit = True
    else:
        if not root.is_dir():
            print(f"ERROR: checklists directory not found: {root}", file=sys.stderr)
            return 1
        for candidate in sorted(root.rglob("*")):
            if (
                candidate.is_file()
                and candidate.name != ".DS_Store"
                and candidate.suffix != ".json"
            ):
                rel_stray = candidate.relative_to(root).as_posix()
                stray_errors.append(
                    f"{rel_stray}: unexpected non-JSON file under checklists/ (commit JSON only)"
                )
        targets = sorted(root.rglob("*.json"))
        explicit = False

    if not targets:
        print("ERROR: no checklist JSON files found to validate.", file=sys.stderr)
        return 1

    all_errors: list[str] = list(stray_errors)
    house_checked = 0
    schema_only = 0

    for target in targets:
        try:
            rel = target.relative_to(root).as_posix()
        except ValueError:
            rel = target.as_posix()

        if args.no_house_style:
            enforce_house = False
        elif explicit:
            enforce_house = True
        else:
            enforce_house = rel not in LEGACY_HOUSE_STYLE_EXEMPT

        if enforce_house:
            house_checked += 1
        else:
            schema_only += 1

        all_errors.extend(
            validate_checklist(target, root, check_house_style=enforce_house)
        )

    if all_errors:
        for err in all_errors:
            print(f"FAIL: {err}", file=sys.stderr)
        print(
            f"\nValidation failed with {len(all_errors)} error(s) across {len(targets)} file(s).",
            file=sys.stderr,
        )
        return 1

    print(
        f"OK: validated {len(targets)} checklist(s) "
        f"({house_checked} schema + house-style, {schema_only} schema-only)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
