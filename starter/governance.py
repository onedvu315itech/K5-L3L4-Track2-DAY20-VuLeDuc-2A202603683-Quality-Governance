import re

from lib.types import (AccessRequest, Classification, Decision, GatewayConnection,
                       PiiSpan, PiiType, Principal)
from lib.vn_codes import PROVINCE_CODES

# Mẫu email cấp sẵn. Mẫu điện thoại và CCCD viết theo bảng trong docs/POLICY.md.
_EMAIL = r"[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,63}"

# Câu lệnh cố định của PEP. Tham số duy nhất là vùng lấy từ Decision.
_QUERY = ("SELECT order_id, region, order_status, amount_vnd, masked_email, delivery_note "
          "FROM serving.orders_agent WHERE region = ? ORDER BY order_id")



def detect_pii(value: str | None) -> PiiType | None:
    """Nhận một giá trị chuỗi hoặc None.
    Trả EMAIL, PHONE, NATIONAL_ID khi toàn giá trị khớp, ngược lại trả None.
    Giá trị trống và mã đơn lẫn trong chuỗi được loại. Xét mã tỉnh cho CCCD.
    Số di động có 9 chữ số sau +84 có thể khớp PHONE, còn hotline 1900 6868 thì không.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not isinstance(value, str) or value.strip() == "":
        return None

    # Kiểm tra email
    if re.fullmatch(_EMAIL, value.strip()):
        return "EMAIL"

    # Kiểm tra số điện thoại Việt Nam
    phone_pattern = r"(?:\+84|0)[ .-]?[35789](?:[ .-]?[0-9]){8}"
    if re.fullmatch(phone_pattern, value):
        return "PHONE"

    # Kiểm tra CCCD (mã quốc gia + mã tỉnh + số định danh)
    national_id_pattern = r"[0-9]{12}"
    if re.fullmatch(national_id_pattern, value):
        province_code = value[:3]
        if province_code in PROVINCE_CODES:
            return "NATIONAL_ID"

    return None


def find_pii_spans(text: str) -> list[PiiSpan]:
    """Nhận văn bản tự do, ví dụ ghi chú giao hàng.
    Trả danh sách PiiSpan theo thứ tự vị trí, offset đầu bao gồm và cuối loại trừ.
    Văn bản rỗng cho danh sách rỗng. Bỏ match nằm giữa mã nghiệp vụ và tránh span chồng lấp.
    Chuỗi `Mã 240000` có 0 span. Chuỗi chứa một email độc lập có 1 span.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    spans: list[PiiSpan] = []
    if not text:
        return spans

    # Tìm tất cả các span email
    for match in re.finditer(rf"(?<![\w.@]){_EMAIL}(?![\w@-])", text):
        start, end = match.span()
        spans.append(PiiSpan(start=start, end=end, type="EMAIL"))

    # Tìm tất cả các span số điện thoại Việt Nam
    phone_pattern = r"(?<![\w.+-])(?:\+84|0)[ .-]?[35789](?:[ .-]?[0-9]){8}(?![\w]|[ .-][0-9])"
    for match in re.finditer(phone_pattern, text):
        start, end = match.span()
        spans.append(PiiSpan(start=start, end=end, type="PHONE"))

    # Tìm tất cả các span CCCD
    national_id_pattern = r"(?<![\w.-])[0-9]{12}(?![\w]|[ .-][0-9])"
    for match in re.finditer(national_id_pattern, text):
        start, end = match.span()
        province_code = text[start:start + 3]
        if province_code in PROVINCE_CODES:
            spans.append(PiiSpan(start=start, end=end, type="NATIONAL_ID"))

    # Sắp xếp các span theo vị trí bắt đầu và loại bỏ chồng lấp
    spans.sort(key=lambda span: span.start)
    non_overlapping_spans: list[PiiSpan] = []
    last_end = -1
    for span in spans:
        if span.start >= last_end:
            non_overlapping_spans.append(span)
            last_end = span.end

    return non_overlapping_spans


def classify_columns(samples: dict[str, list[str | None]],
                     threshold: float = 0.8) -> dict[str, Classification]:
    """Nhận ánh xạ tên cột sang danh sách mẫu và ngưỡng từ 0 đến 1.
    Trả ánh xạ tên cột sang nhãn Classification.
    Bỏ mẫu trống. Cột là restricted khi tỉ lệ giá trị detect_pii nhận ra đạt ngưỡng,
    ngược lại là internal. Khi không có mẫu sử dụng được, mặc định restricted.
    4/5 giá trị khớp ở ngưỡng 0,8 cho nhãn restricted.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    for col, values in samples.items():
        non_empty_values = [v for v in values if isinstance(v, str) and v.strip() != ""]
        if not non_empty_values:
            samples[col] = "restricted"
            continue
        match_count = sum(1 for v in non_empty_values if detect_pii(v) is not None)
        match_ratio = match_count / len(non_empty_values)
        samples[col] = "restricted" if match_ratio >= threshold else "internal"
    return {col: samples[col] for col in samples}


def decide(principal: Principal | None, request: AccessRequest) -> Decision:
    """Nhận principal từ registry hoặc None và một AccessRequest.
    Trả Decision gồm allow, mã nguyên nhân và vùng tin cậy khi cho phép.
    Thiếu principal, sai danh tính hoặc thiếu vùng bị từ chối. Xét đúng thứ tự lý do.
    Ma trận 8 request fixture có 2 allow và 6 deny, trong đó agent NORTH yêu cầu SOUTH bị từ chối.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if principal is None or principal.principal_id != request.principal_id:
        return Decision(allow=False, reason="UNKNOWN_PRINCIPAL", region=None)
    if principal.role != "agent":
        return Decision(allow=False, reason="ROLE_DENIED", region=None)
    if request.action != "read":
        return Decision(allow=False, reason="ACTION_DENIED", region=None)
    if request.resource != "orders_agent":
        return Decision(allow=False, reason="RESOURCE_DENIED", region=None)
    if principal.region not in {"NORTH", "CENTRAL", "SOUTH"} or request.region != principal.region:
        return Decision(allow=False, reason="REGION_DENIED", region=None)
    return Decision(allow=True, reason="ALLOW_REGION", region=principal.region)


def read_orders(con: GatewayConnection, decision: Decision) -> list[dict]:
    """Nhận kết nối gateway và Decision từ PDP.
    Trả hàng của view agent dưới dạng danh sách dict.
    Deny hoặc không có vùng trả danh sách rỗng và không thực thi SQL.
    Khi cho phép: con.execute(_QUERY, [vùng]) trả cursor; cursor.description cho tên cột
    và cursor.fetchall() cho các hàng.
    Trong fixture, một allow NORTH trả 1 hàng 240.000 VND, một deny thực hiện 0 truy vấn.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not decision.allow or decision.region is None:
        return []
    cursor = con.execute(_QUERY, [decision.region])
    columns = [desc[0] for desc in cursor.description]
    rows = cursor.fetchall()
    return [dict(zip(columns, row)) for row in rows]
