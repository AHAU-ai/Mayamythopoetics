from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any


class CodexValidationError(Exception):
    """Raised when codex or incantation JSON records fail validation."""


def load_json_list(path: Path, label: str) -> list[dict[str, Any]]:
    if not path.exists():
        raise CodexValidationError(f"Missing required {label} file: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise CodexValidationError(f"Invalid JSON in {path}: {exc}") from exc

    if not isinstance(data, list) or not data:
        raise CodexValidationError(f"{label} file must contain a non-empty JSON list: {path}")

    for idx, item in enumerate(data):
        if not isinstance(item, dict):
            raise CodexValidationError(f"{label}[{idx}] must be a JSON object.")
    return data


def validate_non_empty_str(record: dict[str, Any], field: str, record_id: str) -> str:
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise CodexValidationError(f"Record '{record_id}' missing non-empty string field '{field}'.")
    return value.strip()


def validate_optional_audio(
    record: dict[str, Any],
    record_id: str,
    repo_root: Path,
    require_audio_files: bool,
) -> str | None:
    audio_url = record.get("audio_url")
    if audio_url is None:
        return None
    if not isinstance(audio_url, str) or not audio_url.strip():
        raise CodexValidationError(
            f"Record '{record_id}' has invalid 'audio_url' (must be null or non-empty string)."
        )
    cleaned = audio_url.strip()
    if require_audio_files and not cleaned.startswith(("http://", "https://")):
        rel_path = cleaned[2:] if cleaned.startswith("./") else cleaned
        candidate = (repo_root / rel_path).resolve()
        if repo_root.resolve() not in candidate.parents:
            raise CodexValidationError(
                f"Record '{record_id}' audio_url escapes the repository: {cleaned}"
            )
        if not candidate.exists():
            raise CodexValidationError(
                f"Record '{record_id}' references missing audio file: {candidate}"
            )
    return cleaned


def validate_codex_cards(
    cards: list[dict[str, Any]],
    repo_root: Path,
    require_audio_files: bool,
) -> list[dict[str, Any]]:
    seen_ids: set[str] = set()
    normalized: list[dict[str, Any]] = []

    for card in cards:
        card_id = validate_non_empty_str(card, "id", "<unknown>")
        if card_id in seen_ids:
            raise CodexValidationError(f"Duplicate codex card id: '{card_id}'")
        seen_ids.add(card_id)

        branch = validate_non_empty_str(card, "branch", card_id)
        title = validate_non_empty_str(card, "title", card_id)
        kiche = validate_non_empty_str(card, "kiche", card_id)
        english = validate_non_empty_str(card, "english", card_id)

        nahual = card.get("nahual")
        if nahual is not None and (not isinstance(nahual, str) or not nahual.strip()):
            raise CodexValidationError(f"Card '{card_id}' has invalid 'nahual' field.")

        vase_refs = card.get("vase_refs", [])
        if not isinstance(vase_refs, list) or not all(isinstance(v, str) and v.strip() for v in vase_refs):
            raise CodexValidationError(f"Card '{card_id}' field 'vase_refs' must be a list of strings.")

        houses = card.get("xibalba_houses", [])
        if not isinstance(houses, list) or not all(isinstance(h, str) and h.strip() for h in houses):
            raise CodexValidationError(f"Card '{card_id}' field 'xibalba_houses' must be a list of strings.")

        audio_url = validate_optional_audio(card, card_id, repo_root, require_audio_files)

        normalized.append(
            {
                "id": card_id,
                "branch": branch,
                "title": title,
                "kiche": kiche,
                "english": english,
                "nahual": nahual.strip() if isinstance(nahual, str) else None,
                "vase_refs": [v.strip().upper() for v in vase_refs],
                "xibalba_houses": [h.strip() for h in houses],
                "audio_url": audio_url,
                "audio_ready": audio_url is not None,
            }
        )

    return normalized


def validate_vase_rollouts(rollouts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for item in rollouts:
        k_number = validate_non_empty_str(item, "k_number", "<unknown>").upper()
        if k_number in seen:
            raise CodexValidationError(f"Duplicate vase rollout: '{k_number}'")
        seen.add(k_number)
        record = {field: validate_non_empty_str(item, field, k_number)
                  for field in ("title", "branch", "act_stage", "motif", "kerr_url")}
        normalized.append({"k_number": k_number, **record})
    return normalized


def validate_incantations(
    incantations: list[dict[str, Any]],
    repo_root: Path,
    require_audio_files: bool,
) -> list[dict[str, Any]]:
    seen_ids: set[str] = set()
    seen_orders: set[int] = set()
    normalized: list[dict[str, Any]] = []

    for item in incantations:
        inc_id = validate_non_empty_str(item, "id", "<unknown>")
        if inc_id in seen_ids:
            raise CodexValidationError(f"Duplicate incantation id: '{inc_id}'")
        seen_ids.add(inc_id)

        order = item.get("order")
        if not isinstance(order, int) or isinstance(order, bool) or order < 1:
            raise CodexValidationError(f"Incantation '{inc_id}' requires positive integer 'order'.")
        if order in seen_orders:
            raise CodexValidationError(f"Duplicate incantation order: {order}")
        seen_orders.add(order)

        title = validate_non_empty_str(item, "title", inc_id)
        tag = validate_non_empty_str(item, "tag", inc_id)
        note = validate_non_empty_str(item, "note", inc_id)
        kiche = validate_non_empty_str(item, "kiche", inc_id)
        english = validate_non_empty_str(item, "english", inc_id)
        audio_url = validate_optional_audio(item, inc_id, repo_root, require_audio_files)

        normalized.append(
            {
                "id": inc_id,
                "order": order,
                "title": title,
                "tag": tag,
                "note": note,
                "kiche": kiche,
                "english": english,
                "audio_url": audio_url,
                "audio_ready": audio_url is not None,
            }
        )

    normalized.sort(key=lambda r: r["order"])
    return normalized


def build_bundle(repo_root: Path, require_audio_files: bool = False) -> Path:
    data_dir = repo_root / "data"
    cards_raw = load_json_list(data_dir / "codex-cards.json", "codex cards")
    incantations_raw = load_json_list(data_dir / "incantations.json", "incantations")

    rollouts_raw = load_json_list(data_dir / "vase-rollouts.json", "vase rollouts")

    cards = validate_codex_cards(cards_raw, repo_root, require_audio_files)
    rollouts = validate_vase_rollouts(rollouts_raw)
    known_k = {r["k_number"] for r in rollouts}
    for card in cards:
        missing = [v for v in card["vase_refs"] if v not in known_k]
        if missing:
            raise CodexValidationError(f"Card '{card['id']}' references unknown vase(s): {', '.join(missing)}")
    incantations = validate_incantations(incantations_raw, repo_root, require_audio_files)

    bundle = {
        "schema_version": "1.1.0",
        "project": "Ojer Tzij — Mayan Mythopoetics",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "counts": {
            "codex_cards": len(cards),
            "incantations": len(incantations),
            "audio_ready_incantations": sum(1 for i in incantations if i["audio_ready"]),
            "vase_rollouts": len(rollouts),
        },
        "codex_cards": cards,
        "incantations": incantations,
        "vase_rollouts": rollouts,
    }

    output_path = data_dir / "codex-bundle.json"
    output_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate and compile Mayan Mythopoetics codex and incantation JSON files."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to Mayan-Mythopoetics repository root.",
    )
    parser.add_argument(
        "--require-audio-files",
        action="store_true",
        help="Fail if a non-null local audio_url does not exist on disk.",
    )
    args = parser.parse_args()

    out_file = build_bundle(args.repo_root.resolve(), require_audio_files=args.require_audio_files)
    print(f"Compiled codex bundle successfully -> {out_file}")


if __name__ == "__main__":
    main()
