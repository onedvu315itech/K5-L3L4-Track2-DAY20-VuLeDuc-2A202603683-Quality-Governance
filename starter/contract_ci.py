from typing import Literal

from lib.contracts import (contract_columns, contract_primary_key, enum, fixture_valid, logical_type,
                           migration_matches, valid_contract, version)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership


def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    Đổi tên được biểu diễn bằng hai thay đổi. Xét cả enum, khóa chính và mô tả.
    Đổi status thành order_status từ 1.4.0 lên 1.5.0 tạo 2 thay đổi phá tương thích.
    kind thuộc REMOVE, ADD, TYPE, REQUIRED, ENUM, DESCRIPTION, CLASSIFICATION, PRIMARY_KEY.
    classification là BREAKING hoặc COMPATIBLE theo docs/CONTRACT_RULES.md.
    Phần cột mất và cột thêm đã cấp sẵn. Cần bổ sung cột chung và khóa chính.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes = []
    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))
    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))
    # Cột chung: dùng logical_type, enum, required, description, classification.
    # Khóa chính: so contract_primary_key(base) với contract_primary_key(proposed).
    for field in sorted(old.keys() & new.keys()):
        old_col, new_col = old[field], new[field]

        if logical_type(old_col) != logical_type(new_col):
            classification = "COMPATIBLE" if logical_type(old_col) == "int" and logical_type(new_col) == "bigint" else "BREAKING"
            changes.append(Change(field, "TYPE", classification, old_col, new_col))

        old_enum, new_enum = enum(old_col), enum(new_col)
        if old_enum != new_enum:
            if old_enum is not None and (new_enum is None or set(old_enum) < set(new_enum)):
                classification = "COMPATIBLE"
            else:
                classification = "BREAKING"
            changes.append(Change(field, "ENUM", classification, old_col, new_col))

        if bool(old_col.get("required")) != bool(new_col.get("required")):
            classification = "BREAKING" if new_col.get("required") else "COMPATIBLE"
            changes.append(Change(field, "REQUIRED", classification, old_col, new_col))
            
        if old_col.get("description") != new_col.get("description"):
            changes.append(Change(field, "DESCRIPTION", "COMPATIBLE", old_col, new_col))
        if old_col.get("classification") != new_col.get("classification"):
            changes.append(Change(field, "CLASSIFICATION", "COMPATIBLE", old_col, new_col))

    if contract_primary_key(base) != contract_primary_key(proposed):
        changes.append(Change(
            "primary_key", 
            "PRIMARY_KEY", 
            "BREAKING", 
            contract_primary_key(base),
            contract_primary_key(proposed)
        ))

    return changes


def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    Danh sách rỗng có mức tối thiểu patch.
    Thêm 1 cột optional và sửa 1 mô tả yêu cầu minor, ví dụ 1.4.0 lên 1.5.0.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if any(change.classification == "BREAKING" for change in changes):
        return "major"
    if any(change.kind != "DESCRIPTION" for change in changes):
        return "minor"
    return "patch"


def contract_gate(base: Contract, proposed: Contract, migration: Migration | None,
                  trusted_approvals: list[Approval], ownership: Ownership,
                  rows: list[dict[str, object]]) -> CiResult:
    """Nhận base, candidate, migration tùy chọn, registry phê duyệt tin cậy, ownership và các hàng fixture.
    Trả CiResult(decision, reason, fixture_check, changes). decision là PASS hoặc BLOCK.
    reason theo bảng "Thứ tự quyết định" trong docs/CONTRACT_RULES.md. Hai reason khi PASS là
    COMPATIBLE_CHANGE (không tăng major) và MIGRATION_VERIFIED (tăng major).
    fixture_check là SKIPPED khi chưa chạy fixture, PASS hoặc FAIL khi đã chạy.
    version(contract) trả bộ số (major, minor, patch). migration_matches và fixture_valid
    được cấp sẵn trong lib/contracts.py.
    Kiểm hình dạng và phiên bản trước khi kiểm phê duyệt, migration và fixture. Fixture rỗng không xác nhận migration.
    Đổi cột ở 1.5.0 bị BLOCK. Candidate 2.0.0 cần đủ phê duyệt khớp digest và fixture đạt.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if (not valid_contract(base) or not valid_contract(proposed)
            or base.document["id"] != proposed.document["id"]):
        return CiResult("BLOCK", "INVALID_CONTRACT")
    changes = classify_changes(base, proposed)
    old_major, old_minor, old_patch = version(base)
    new_major, new_minor, new_patch = version(proposed)
    needed_bump = required_bump(changes)

    if needed_bump == "major" and new_major <= old_major:
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", changes=changes)

    if new_major < old_major or (
        new_major == old_major and (
            (needed_bump == "minor" and new_minor <= old_minor) 
            or (needed_bump == "patch" and (new_minor, new_patch) <= (old_minor, old_patch))
        )
    ):
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", changes=changes)

    is_major = new_major > old_major
    if is_major:
        approved_set = {
            a.consumer_id for a in trusted_approvals 
            if a.to_version == proposed.document["version"]
            and a.candidate_sha256 == proposed.sha256
        }

        if not (ownership.required_consumers <= approved_set):
            return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", changes=changes)
        if not migration_matches(base, proposed, migration):
            return CiResult("BLOCK", "MIGRATION_MISMATCH", changes=changes)

    if not fixture_valid(proposed, rows, migration if new_major > old_major else None):
        return CiResult("BLOCK", "FIXTURE_FAILED", changes=changes, fixture_check="FAIL")

    return CiResult("PASS", "COMPATIBLE_CHANGE" if not is_major else "MIGRATION_VERIFIED", changes=changes, fixture_check="PASS")
