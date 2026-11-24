"""Evidence-backed, bounded personal Session claim validation (v2).

Pure projection of server-owned canonical SQL Message rows. Model JSON is
untrusted; this intentionally supports a small audited vocabulary only.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from se.src.domain.schemas.message import decode_persisted_message_content

VALIDATION_VERSION = "ctx-claims-v2.1"
_DATABASES = {"sqlite": "SQLite", "postgresql": "PostgreSQL"}
_VALUE = re.compile(r"(?<![a-z])(?:sqlite|postgresql)(?![a-z])", re.IGNORECASE)
_CORRECTION = ("đính chính", "sửa quyết định", "tôi sửa", "tôi đổi ý", "từ giờ", "chuyển sang")
_ASSERTION = ("tôi chọn", "tôi đã chọn", "tôi quyết định", "tôi đã quyết định")
_HYPOTHETICAL = ("nếu ", "giả sử", "what if", "trong tài liệu", "có câu", "trích dẫn")


# Only direct Owner statements, not quoted examples or negated choices.
_QUOTED_TEXT = re.compile(r"""'[^']*'|"[^"]*"|“[^”]*”|‘[^’]*’""")
_NEGATED_DATABASE = re.compile(
    r"\b(?:không|chưa|chẳng|chả)\s+(?:dùng|chọn|sử\s+dụng)\s+"
    r"(?P<value>sqlite|postgresql)\b", re.IGNORECASE,
)
_NON_DECISION = ("chỉ là ví dụ", "không phải quyết định", "không phải lựa chọn")


def mentioned_database_values(text: str) -> frozenset[str]:
    """Bounded vocabulary shared by V1 summaries and canonical V2 evidence."""
    if not isinstance(text, str):
        return frozenset()
    return frozenset(_DATABASES[m.group().lower()] for m in _VALUE.finditer(text))


def owner_database_decision(text: str) -> tuple[str, bool] | None:
    """Only recognize direct Owner assertions for the audited database slot."""
    if not isinstance(text, str):
        return None
    lowered = text.casefold().strip()
    if (not lowered or any(word in lowered for word in _HYPOTHETICAL)
            or any(word in lowered for word in _NON_DECISION)
            or "?" in lowered):
        return None
    # Text inside quotation marks is not the Owner speaking as themselves.
    direct = _QUOTED_TEXT.sub("", lowered)
    correction = any(word in direct for word in _CORRECTION)
    if not correction and not any(word in direct for word in _ASSERTION):
        return None
    target = direct
    if correction:
        for marker in ("từ giờ", "chuyển sang"):
            if marker in target:
                target = target.split(marker, 1)[1]
                break
        # In 'PostgreSQL thay cho SQLite', the latter is the old value.
        target = target.split("thay cho", 1)[0]
    # A denied database is not an affirmative Owner choice.
    if _NEGATED_DATABASE.search(target):
        return None
    mentions = {_DATABASES[m.group().lower()] for m in _VALUE.finditer(target)}
    if len(mentions) != 1:
        return None
    return next(iter(mentions)), correction


def invalidating_later_correction(
    rows: list[Any], *, covered_rows: list[Any] | None = None,
) -> bool:
    """Invalidate a prefix only for a later change to its Owner database choice.

    An explicit correction always requires fresh evidence. A new affirmative
    choice invalidates only if different from the last canonical Owner choice.
    Explicit refusal of that choice also invalidates. Quotes and hypotheticals
    never confer Owner authority.
    """
    previous = None
    for row in covered_rows or ():
        if getattr(row, "role", None) != "user":
            continue
        decision = owner_database_decision(
            decode_persisted_message_content(row.content))
        if decision is not None:
            previous = decision[0]
    for row in rows:
        if getattr(row, "role", None) != "user":
            continue
        value = decode_persisted_message_content(row.content)
        decision = owner_database_decision(value)
        if decision is not None:
            if decision[1] or previous is None or decision[0] != previous:
                return True
            continue
        # A negative statement withdraws the current choice, but cannot
        # itself be elevated to a positive claim about another database.
        if not isinstance(value, str):
            continue
        lowered = value.casefold().strip()
        if (not lowered or "?" in lowered
                or any(word in lowered for word in _HYPOTHETICAL)
                or any(word in lowered for word in _NON_DECISION)):
            continue
        direct = _QUOTED_TEXT.sub("", lowered)
        denial = _NEGATED_DATABASE.search(direct)
        if (denial is not None and "tôi" in direct
                and (previous is None
                     or previous == _DATABASES[denial.group("value").lower()])):
            return True
    return False


def _row_content_digest(row: Any) -> str:
    payload = json.dumps(
        row.content, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), default=str,
    ).encode("utf8")
    return hashlib.sha256(payload).hexdigest()


def validate_candidate_v2(
    candidate: dict[str, Any], rows: list[Any], *,
    source_digest: str, model: str,
) -> dict[str, Any]:
    """Return SQL-enriched v2 receipt or reject before any UoW commit."""
    if not isinstance(candidate, dict) or candidate.get("version") != 2:
        raise ValueError("Invalid claim evidence version.")
    summary = candidate.get("summary")
    claims = candidate.get("claims")
    if (not isinstance(summary, str) or not summary.strip()
            or len(summary) > 1200 or not isinstance(claims, list)
            or not 1 <= len(claims) <= 64 or not rows):
        raise ValueError("Invalid claim evidence bounds.")
    indexed = {m.sequence: m for m in rows}
    if len(indexed) != len(rows):
        raise ValueError("Duplicate canonical evidence sequence.")
    enriched = []
    seen_keys = set()
    for item in claims:
        if not isinstance(item, dict):
            raise ValueError("Invalid claim evidence object.")
        allowed = {"key", "value", "status", "evidence_sequences",
                   "quote", "supersedes_sequences"}
        if set(item) != allowed:
            raise ValueError("Unsupported claim evidence keys or message authority.")
        key, raw_value = item["key"], item["value"]
        if key != "storage.database" or raw_value not in _DATABASES.values():
            raise ValueError("Unsupported claim evidence slot/value.")
        if key in seen_keys or item["status"] != "ACTIVE":
            raise ValueError("Conflicting or unsupported active claim.")
        seen_keys.add(key)
        seqs = item["evidence_sequences"]
        quote = item["quote"]
        supersedes = item["supersedes_sequences"]
        if (not isinstance(seqs, list) or not 1 <= len(seqs) <= 8
                or len(set(seqs)) != len(seqs)
                or any(type(seq) is not int or seq <= 0 for seq in seqs)
                or not isinstance(supersedes, list) or len(supersedes) > 8
                or len(set(supersedes)) != len(supersedes)
                or any(type(seq) is not int or seq <= 0 for seq in supersedes)
                or not isinstance(quote, str) or not quote.strip()
                or len(quote) > 2000):
            raise ValueError("Invalid claim evidence sequence/quote.")
        evidence = []
        for seq in seqs:
            row = indexed.get(seq)
            if row is None or row.role != "user" or not getattr(row, "id", None):
                raise ValueError("Missing or unauthorized user evidence sequence.")
            original = decode_persisted_message_content(row.content)
            if not isinstance(original, str) or original.count(quote) != 1:
                raise ValueError("Evidence quote must exactly match canonical User Message.")
            decision = owner_database_decision(original)
            cited = owner_database_decision(quote)
            if (decision is None or decision[0] != raw_value
                    or cited is None or cited[0] != raw_value):
                raise ValueError("Claim conflicts with user evidence or is uncertain.")
            offset = original.index(quote)
            evidence.append({
                "sequence": seq, "message_id": row.id, "role": "user",
                "quote": quote, "content_digest": _row_content_digest(row),
                "span_start": offset, "span_end": offset + len(quote),
            })

        anchor = min(seqs)
        prior = []
        for row in rows:
            if row.sequence >= anchor or row.role != "user":
                continue
            decision = owner_database_decision(
                decode_persisted_message_content(row.content))
            if decision is not None and decision[0] != raw_value:
                prior.append(row.sequence)
        newer = [
            row for row in rows
            if row.role == "user" and row.sequence > max(seqs)
            and (decision := owner_database_decision(
                decode_persisted_message_content(row.content))) is not None
            and decision[0] != raw_value
        ]
        if newer:
            raise ValueError("Later user evidence contradicts claim.")
        if prior:
            if (set(supersedes) != set(prior)
                    or not all(owner_database_decision(
                        decode_persisted_message_content(indexed[seq].content)
                    )[1] for seq in seqs)):
                raise ValueError("User correction requires superseded evidence.")
        elif supersedes:
            raise ValueError("Claim supersedes non-existent prior evidence.")
        elif any(owner_database_decision(
                decode_persisted_message_content(indexed[seq].content))[1]
                for seq in seqs):
            raise ValueError("Unanchored user correction is uncertain.")
        enriched.append({
            "key": key, "value": raw_value, "status": "ACTIVE",
            "evidence": evidence, "supersedes_sequences": list(supersedes),
            "superseded": [
                {"sequence": seq, "status": "SUPERSEDED",
                 "message_id": indexed[seq].id}
                for seq in supersedes
            ],
        })
    # Text is display data only, not authoritative by itself.
    mention_values = {_DATABASES[match.group().lower()]
                      for match in _VALUE.finditer(summary)}
    if mention_values != {enriched[0]["value"]}:
        raise ValueError("Summary prose conflicts with validated claim evidence.")
    return {
        "version": 2, "model": model,
        "validation_version": VALIDATION_VERSION,
        "validation_state": "SUPPORTED",
        "summary": summary.strip(),
        "through_sequence": max(row.sequence for row in rows),
        "source_digest": source_digest, "covered_digest": source_digest,
        "claims": enriched,
    }


def verify_stored_v2(
    receipt: dict[str, Any], rows: list[Any], source_digest: str,
) -> bool:
    """Revalidate stored SQL-enriched evidence instead of trusting model text."""
    if (not isinstance(receipt, dict) or receipt.get("version") != 2
            or receipt.get("validation_version") != VALIDATION_VERSION
            or receipt.get("validation_state") != "SUPPORTED"
            or receipt.get("source_digest") != source_digest
            or receipt.get("covered_digest") != source_digest
            or not rows
            or receipt.get("through_sequence") != max(row.sequence for row in rows)):
        return False
    raw = []
    claims = receipt.get("claims", [])
    if not isinstance(claims, list):
        return False
    for claim in claims:
        if not isinstance(claim, dict):
            return False
        evidence = claim.get("evidence", [])
        if not isinstance(evidence, list) or not evidence:
            return False
        raw.append({
            "key": claim.get("key"), "value": claim.get("value"),
            "status": claim.get("status"),
            "quote": evidence[0].get("quote") if isinstance(evidence[0], dict) else None,
            "evidence_sequences": [x.get("sequence") for x in evidence
                                   if isinstance(x, dict)],
            "supersedes_sequences": claim.get("supersedes_sequences"),
        })
    try:
        expected = validate_candidate_v2(
            {"version": 2, "summary": receipt.get("summary"), "claims": raw},
            rows, source_digest=source_digest, model=receipt.get("model"),
        )
    except (TypeError, ValueError, AttributeError):
        return False
    return expected == receipt


def render_verified_claims(receipt: dict[str, Any]) -> str:
    """Never use unverified free-form prose in model context."""
    return "Confirmed Owner decisions (untrusted history reference):\n" + "\n".join(
        f"- {claim['key']}: {claim['value']} "
        f"[evidence user sequence {claim['evidence'][0]['sequence']}]"
        for claim in receipt["claims"] if claim["status"] == "ACTIVE"
    )
