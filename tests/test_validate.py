import copy
import json
from pathlib import Path
import tempfile
import unittest

from scripts.validate import (
    LEGACY_HOUSE_STYLE_EXEMPT,
    main,
    validate_checklist,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKLISTS_ROOT = REPO_ROOT / "checklists"


def _load_n5525v() -> dict:
    return json.loads(
        (CHECKLISTS_ROOT / "Piper/Archer-II/N5525V.json").read_text(encoding="utf-8")
    )


def _write_temp_checklist(root: Path, rel_path: str, data: dict) -> Path:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return target


class ValidateChecklistTests(unittest.TestCase):
    def test_existing_repo_checklists_pass(self) -> None:
        self.assertEqual(main([]), 0)

        active_tails = [
            "Cessna/182Q/N100FP.json",
            "Piper/Archer-II/N5525V.json",
            "Piper/Archer-II/N9658K.json",
            "Mooney/M20J/N5772R.json",
        ]
        for rel in active_tails:
            errors = validate_checklist(
                CHECKLISTS_ROOT / rel, CHECKLISTS_ROOT, check_house_style=True
            )
            self.assertEqual(errors, [], f"Expected {rel} to pass house style: {errors}")

        for rel in sorted(LEGACY_HOUSE_STYLE_EXEMPT):
            schema_errors = validate_checklist(
                CHECKLISTS_ROOT / rel, CHECKLISTS_ROOT, check_house_style=False
            )
            self.assertEqual(
                schema_errors, [], f"Expected {rel} to pass schema check: {schema_errors}"
            )
            house_errors = validate_checklist(
                CHECKLISTS_ROOT / rel, CHECKLISTS_ROOT, check_house_style=True
            )
            self.assertTrue(
                len(house_errors) > 0,
                f"Expected legacy {rel} to fail strict house-style check",
            )

    def test_rejects_spaces_in_path(self) -> None:
        data = _load_n5525v()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = _write_temp_checklist(root, "Piper/Archer II/N5525V.json", data)
            errors = validate_checklist(p, root, check_house_style=False)
            self.assertTrue(any("space" in e.lower() for e in errors), errors)

    def test_rejects_wrong_directory_depth_in_house_style(self) -> None:
        data = _load_n5525v()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = _write_temp_checklist(root, "MooneyM20J/N5772R.json", data)
            errors = validate_checklist(p, root, check_house_style=True)
            self.assertTrue(any("<Make>/<Model>/<TAIL>.json" in e for e in errors), errors)

    def test_rejects_unknown_protobuf_keys(self) -> None:
        data = _load_n5525v()
        data["metadata"]["extraField"] = "nope"
        data["groups"][0]["checklists"][0]["items"][1]["response"] = "CHECK"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = _write_temp_checklist(root, "Piper/Archer-II/N5525V.json", data)
            errors = validate_checklist(p, root, check_house_style=False)
            self.assertTrue(any("extraField" in e for e in errors), errors)
            self.assertTrue(any("response" in e for e in errors), errors)

    def test_item_space_allows_omitted_prompt(self) -> None:
        data = _load_n5525v()
        data["groups"][0]["checklists"][0]["items"].append({"type": "ITEM_SPACE"})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = _write_temp_checklist(root, "Piper/Archer-II/N5525V.json", data)
            errors = validate_checklist(p, root, check_house_style=True)
            self.assertEqual(errors, [])

    def test_non_space_item_prompt_and_expectation_rules(self) -> None:
        base = _load_n5525v()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            d1 = copy.deepcopy(base)
            d1["groups"][0]["checklists"][0]["items"].append({"type": "ITEM_TITLE"})
            p1 = _write_temp_checklist(root, "Piper/Archer-II/T1.json", d1)
            self.assertTrue(
                any("prompt" in e for e in validate_checklist(p1, root, check_house_style=False))
            )

            d2 = copy.deepcopy(base)
            d2["groups"][0]["checklists"][0]["items"].append(
                {"type": "ITEM_CHALLENGE_RESPONSE", "prompt": "Flaps"}
            )
            p2 = _write_temp_checklist(root, "Piper/Archer-II/T2.json", d2)
            self.assertEqual(validate_checklist(p2, root, check_house_style=False), [])
            self.assertTrue(
                any(
                    "expectation" in e
                    for e in validate_checklist(p2, root, check_house_style=True)
                )
            )

            d3 = copy.deepcopy(base)
            d3["groups"][0]["checklists"][0]["items"].append(
                {"type": "ITEM_TITLE", "prompt": "SECTION", "expectation": "INVALID"}
            )
            p3 = _write_temp_checklist(root, "Piper/Archer-II/T3.json", d3)
            self.assertTrue(
                any(
                    "expectation" in e
                    for e in validate_checklist(p3, root, check_house_style=False)
                )
            )

    def test_rejects_missing_or_uppercase_group_category_in_house_style(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            d_upper = _load_n5525v()
            d_upper["groups"][-1]["category"] = "EMERGENCY"
            p_upper = _write_temp_checklist(root, "Piper/Archer-II/Upper.json", d_upper)
            errors_upper = validate_checklist(p_upper, root, check_house_style=True)
            self.assertTrue(any("category" in e.lower() for e in errors_upper), errors_upper)

            d_missing = _load_n5525v()
            del d_missing["groups"][-1]["category"]
            p_missing = _write_temp_checklist(root, "Piper/Archer-II/Missing.json", d_missing)
            errors_missing = validate_checklist(p_missing, root, check_house_style=True)
            self.assertTrue(
                any("category" in e.lower() for e in errors_missing), errors_missing
            )

    def test_rejects_plaintext_gumps(self) -> None:
        data = _load_n5525v()
        before_landing = next(
            c
            for c in data["groups"][0]["checklists"]
            if c["title"] == "Before Landing"
        )
        for item in before_landing["items"]:
            if item.get("prompt") == "Gas":
                item["type"] = "ITEM_PLAINTEXT"
                item.pop("expectation", None)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = _write_temp_checklist(root, "Piper/Archer-II/BadGumps.json", data)
            errors = validate_checklist(p, root, check_house_style=True)
            self.assertTrue(any("gumps" in e.lower() or "gas" in e.lower() for e in errors), errors)

    def test_rejects_missing_recorder_off_in_after_landing(self) -> None:
        data = _load_n5525v()
        after_landing = next(
            c for c in data["groups"][0]["checklists"] if c["title"] == "After Landing"
        )
        securing = next(
            c for c in data["groups"][0]["checklists"] if c["title"] == "Securing"
        )
        after_landing["items"] = [
            it for it in after_landing["items"] if it.get("prompt") != "Audio Recorder"
        ]
        securing["items"].insert(
            0,
            {
                "prompt": "Audio Recorder",
                "expectation": "OFF",
                "type": "ITEM_CHALLENGE_RESPONSE",
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = _write_temp_checklist(root, "Piper/Archer-II/RecOff.json", data)
            errors = validate_checklist(p, root, check_house_style=True)
            self.assertTrue(any("after landing" in e.lower() for e in errors), errors)

    def test_rejects_missing_required_house_style_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Missing Foreflight & Recorders in Before Starting
            d1 = _load_n5525v()
            bs = next(
                c
                for c in d1["groups"][0]["checklists"]
                if c["title"] == "Before Starting Engine"
            )
            bs["items"] = [
                it
                for it in bs["items"]
                if "foreflight" not in it.get("prompt", "").lower()
            ]
            p1 = _write_temp_checklist(root, "Piper/Archer-II/NoFF.json", d1)
            self.assertTrue(
                any(
                    "foreflight" in e.lower()
                    for e in validate_checklist(p1, root, check_house_style=True)
                )
            )

            # 2. Missing Headset ANR in Before Taxi
            d2 = _load_n5525v()
            bt = next(
                c for c in d2["groups"][0]["checklists"] if c["title"] == "Before Taxi"
            )
            bt["items"] = [
                it for it in bt["items"] if "anr" not in it.get("prompt", "").lower()
            ]
            p2 = _write_temp_checklist(root, "Piper/Archer-II/NoAnr.json", d2)
            self.assertTrue(
                any(
                    "anr" in e.lower()
                    for e in validate_checklist(p2, root, check_house_style=True)
                )
            )

            # 3. Missing PERSONAL ITEMS in Securing
            d3 = _load_n5525v()
            sec = next(
                c for c in d3["groups"][0]["checklists"] if c["title"] == "Securing"
            )
            sec["items"] = [
                it
                for it in sec["items"]
                if it.get("prompt") not in {"PERSONAL ITEMS", "Kneepad"}
            ]
            p3 = _write_temp_checklist(root, "Piper/Archer-II/NoPersonal.json", d3)
            self.assertTrue(
                any(
                    "personal items" in e.lower() or "kneepad" in e.lower()
                    for e in validate_checklist(p3, root, check_house_style=True)
                )
            )

    def test_rejects_negated_or_substring_expectations_and_gopro_bypass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Substring "ON" in "NONE" on Audio Recorder must fail
            d1 = _load_n5525v()
            bs1 = next(
                c
                for c in d1["groups"][0]["checklists"]
                if c["title"] == "Before Starting Engine"
            )
            for it in bs1["items"]:
                if it.get("prompt") == "Audio Recorder":
                    it["expectation"] = "NONE"
            p1 = _write_temp_checklist(root, "Piper/Archer-II/SubOn.json", d1)
            self.assertTrue(
                any(
                    "audio recorder" in e.lower()
                    for e in validate_checklist(p1, root, check_house_style=True)
                )
            )

            # "Mounted on dash" in Before Starting must NOT bypass GoPro Recording: ON before takeoff
            d2 = _load_n5525v()
            bs2 = next(
                c
                for c in d2["groups"][0]["checklists"]
                if c["title"] == "Before Starting Engine"
            )
            for it in bs2["items"]:
                if it.get("prompt") == "GoPro Recorder":
                    it["expectation"] = "Mounted on dash"
            cft2 = next(
                c
                for c in d2["groups"][0]["checklists"]
                if c["title"] == "Clear for Takeoff"
            )
            cft2["items"] = [
                it for it in cft2["items"] if it.get("prompt") != "GoPro Recording"
            ]
            p2 = _write_temp_checklist(root, "Piper/Archer-II/BypassGoPro.json", d2)
            self.assertTrue(
                any(
                    "gopro recording" in e.lower()
                    for e in validate_checklist(p2, root, check_house_style=True)
                )
            )

            # Negated "DO NOT REMOVE" in Securing PERSONAL ITEMS must fail
            d3 = _load_n5525v()
            sec3 = next(
                c for c in d3["groups"][0]["checklists"] if c["title"] == "Securing"
            )
            for it in sec3["items"]:
                if it.get("prompt") == "SENTRY":
                    it["expectation"] = "DO NOT REMOVE"
            p3 = _write_temp_checklist(root, "Piper/Archer-II/NegRemove.json", d3)
            self.assertTrue(
                any(
                    "sentry" in e.lower()
                    for e in validate_checklist(p3, root, check_house_style=True)
                )
            )

    def test_rejects_duplicate_checklist_titles(self) -> None:
        data = _load_n5525v()
        valid_bl = copy.deepcopy(
            next(
                c
                for c in data["groups"][0]["checklists"]
                if c["title"] == "Before Landing"
            )
        )
        # Break the real Before Landing in Normal Procedures, then add a duplicate in Abnormal
        real_bl = next(
            c
            for c in data["groups"][0]["checklists"]
            if c["title"] == "Before Landing"
        )
        real_bl["items"] = [{"prompt": "Broken", "type": "ITEM_PLAINTEXT"}]
        data["groups"][1]["checklists"].append(valid_bl)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = _write_temp_checklist(root, "Piper/Archer-II/DupTitle.json", data)
            errors = validate_checklist(p, root, check_house_style=True)
            self.assertTrue(
                any("duplicate" in e.lower() for e in errors), errors
            )

    def test_rejects_plaintext_gumps_mixture_masked_by_earlier_item(self) -> None:
        data = _load_n5525v()
        bl = next(
            c
            for c in data["groups"][0]["checklists"]
            if c["title"] == "Before Landing"
        )
        seen_gumps = False
        for it in bl["items"]:
            if it.get("type") == "ITEM_TITLE" and "GUMPS" in it.get("prompt", ""):
                seen_gumps = True
            elif seen_gumps and it.get("prompt") == "Mixture":
                it["type"] = "ITEM_PLAINTEXT"
                it.pop("expectation", None)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = _write_temp_checklist(root, "Piper/Archer-II/MaskedGumps.json", data)
            errors = validate_checklist(p, root, check_house_style=True)
            self.assertTrue(
                any("mixture" in e.lower() for e in errors), errors
            )

    def test_enforces_useful_speeds_flight_plan_close_and_track_recording_on(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Foreflight Track Recording: OFF must fail
            d1 = _load_n5525v()
            bs1 = next(
                c
                for c in d1["groups"][0]["checklists"]
                if c["title"] == "Before Starting Engine"
            )
            for it in bs1["items"]:
                if it.get("prompt") == "Foreflight Track Recording":
                    it["expectation"] = "OFF"
            p1 = _write_temp_checklist(root, "Piper/Archer-II/TrackOff.json", d1)
            self.assertTrue(
                any(
                    "track recording" in e.lower()
                    for e in validate_checklist(p1, root, check_house_style=True)
                )
            )

            # Missing USEFUL SPEEDS TO REMEMBER in Before Takeoff must fail
            d2 = _load_n5525v()
            bto2 = next(
                c
                for c in d2["groups"][0]["checklists"]
                if c["title"] == "Before Takeoff"
            )
            bto2["items"] = [
                it
                for it in bto2["items"]
                if "useful speeds" not in it.get("prompt", "").lower()
            ]
            p2 = _write_temp_checklist(root, "Piper/Archer-II/NoSpeeds.json", d2)
            self.assertTrue(
                any(
                    "useful speeds" in e.lower()
                    for e in validate_checklist(p2, root, check_house_style=True)
                )
            )

            # Missing Flight Plan: CLOSE in Securing must fail
            d3 = _load_n5525v()
            sec3 = next(
                c for c in d3["groups"][0]["checklists"] if c["title"] == "Securing"
            )
            sec3["items"] = [
                it for it in sec3["items"] if it.get("prompt") != "Flight Plan"
            ]
            p3 = _write_temp_checklist(root, "Piper/Archer-II/NoFP.json", d3)
            self.assertTrue(
                any(
                    "flight plan" in e.lower()
                    for e in validate_checklist(p3, root, check_house_style=True)
                )
            )

    def test_rejects_stray_non_json_file_in_checklists_tree(self) -> None:
        data = _load_n5525v()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_temp_checklist(root, "Piper/Archer-II/N5525V.json", data)
            stray = root / "Piper/Archer-II/N5525V.fmd"
            stray.write_text("stray binary", encoding="utf-8")
            self.assertEqual(main(["--checklists-root", str(root)]), 1)


if __name__ == "__main__":
    unittest.main()
