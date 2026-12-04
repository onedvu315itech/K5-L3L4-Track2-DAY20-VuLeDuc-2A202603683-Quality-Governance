from lib.types import BatchAction, RuleResult, RuleSpec


def summarize_rule(rule: RuleSpec, eligible_count: int, bad_ids: list[str]) -> RuleResult:
    """Nhận đặc tả rule, số đơn vị đủ điều kiện và danh sách ID lỗi có thể lặp.
    Trả RuleResult có ID chuẩn hóa, tỷ lệ đạt, outcome, severity và action.
    Mẫu số 0 cho NO_DATA và tỷ lệ None. Báo lỗi nếu số ID lỗi phân biệt vượt mẫu số.
    Q01 có 2/3 đơn vị lỗi, tỷ lệ đạt là 1/3. Q06 có 1/20 đơn vị lỗi vẫn đạt 0,95.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    clean_bad_ids = sorted(set(bad_ids))

    if eligible_count < 0 or len(clean_bad_ids) > eligible_count:
        raise ValueError("Invalid eligible_count or bad_ids")

    if eligible_count == 0:
        no_data_action = "WARN" if rule.severity == "WARN" else "HOLD"
        return RuleResult(
            rule_id=rule.rule_id,
            eligible_count=eligible_count,
            bad_ids=clean_bad_ids,
            pass_rate=None,
            outcome="NO_DATA",
            severity=rule.severity,
            action=no_data_action,
        )

    good_count = eligible_count - len(clean_bad_ids)
    pass_rate = good_count / eligible_count

    is_pass = (good_count * 100) >= (rule.threshold * eligible_count)

    final_outcome = "PASS" if is_pass else "FAIL"
    final_action = "PASS" if is_pass else rule.action

    return RuleResult(
        rule_id=rule.rule_id,
        eligible_count=eligible_count,
        bad_ids=clean_bad_ids,
        pass_rate=pass_rate,
        outcome=final_outcome,
        severity=rule.severity,
        action=final_action,
    )

def decide_action(results: list[RuleResult]) -> BatchAction:
    """Nhận danh sách RuleResult của cùng lô.
    Trả BatchAction nghiêm trọng nhất theo thứ tự của rule.
    Danh sách rỗng trả PASS.
    Một kết quả WARN và một kết quả QUARANTINE cho action QUARANTINE.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    if not results:
        return "PASS"

    PRIORITY = {
        "PASS": 0,
        "WARN": 1,
        "QUARANTINE": 2,
        "HOLD": 3,
    }

    worst_action = "PASS"
    for result in results:
        if PRIORITY[result.action] > PRIORITY[worst_action]:
            worst_action = result.action

    return worst_action
