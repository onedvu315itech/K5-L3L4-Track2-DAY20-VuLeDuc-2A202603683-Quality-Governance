# Báo cáo công bố orders

Trả lời năm câu R7 bằng kết quả của chính lần chạy đã nộp. Mỗi câu 3–6 câu văn, toàn báo cáo tối đa 2 trang. Nêu số đo hoặc ID, đường dẫn và cơ chế tạo kết quả.

Giữ các tiêu đề và viết câu trả lời ngay dưới dòng nguồn số liệu.

## R1 · Chất lượng và đối soát

Trên dữ liệu tích hợp, từng chiều có bao nhiêu đơn vị lỗi và action nào được áp dụng? Rule nào dùng `WARN` thay cho `HOLD`, và điều gì xảy ra nếu đổi mức? Vì sao Gold so theo nhóm? Dẫn chênh lệch O-1042.

Nguồn số liệu: `results/quality.json` (khóa `integration`), `results/integration.json`, `results/gate.json` (`hold.order_diffs`).

Trên dữ liệu tích hợp (results/quality.json, results/integration.json), kết quả sáu phép đo gồm: Q01 (accuracy) có 32/4054 đơn vị lỗi (FAIL, action HOLD); Q02 (consistency) có 8/2000 đơn vị lỗi (FAIL, action HOLD); Q03 (completeness) có 9/4252 đơn vị lỗi (FAIL, action QUARANTINE); Q04 (validity) có 27/4252 đơn vị lỗi (FAIL, action QUARANTINE); Q05 (uniqueness) có 162/4090 đơn vị lỗi (FAIL, action WARN); và Q06 (timeliness) có 60/4252 đơn vị lỗi, đạt 98,59% >= 95% (PASS, action PASS, late_receipt_notice = "WARN"). Hành động tổng đầu vào của lô là HOLD (naive_decision = "HOLD"); sau bước phục hồi loại bỏ 107 bản ghi cách ly, silver_decision đạt "PUBLISH" với 1.630 dòng Gold và tổng 358.429.000 VND trên 42 nhóm. Trong results/gate.json (hold.order_diffs), đơn O-1042 có 240.000 VND ở Silver nhưng bị cộng lặp thành 480.000 VND ở ứng viên ngây thơ.

## R2 · Nguồn đối chứng

Chỉ ra một đơn cụ thể bị Q01 bắt nhưng qua Q04. Vì sao validity chưa đủ để bảo đảm accuracy và hệ thật cần nguồn đối chứng gì?

Nguồn số liệu: `results/quarantine.jsonl` (dòng `rule_id` = `Q01`), `data/integration/order_events.jsonl` (đọc dòng theo `raw_ref`), `data/integration/payments_ledger.csv`.

Trong results/quarantine.jsonl, bản ghi có ingest_id = "orders:0:816" bị Q01 gắn mã ACCURACY_MISMATCH tại raw_ref = "order_events.jsonl#L817". Đối chiếu dòng 817 của data/integration/order_events.jsonl, đơn order_id = "O-00141" (source_seq = 2) có status = "paid" và amount_vnd = 261500 là số nguyên không âm kèm trạng thái hợp lệ nên hoàn toàn vượt qua Q04. Tuy nhiên, tại data/integration/payments_ledger.csv (dòng 291), số tiền thanh toán thực tế của (O-00141, 2) là 261.000 VND thay vì 261.500 VND.

## R3 · Hợp đồng và RACI

Giải thích ba kết quả bằng reason trong JUnit. Đề xuất version, thời gian giữ song song hai cột và người duyệt khi đổi `status` sang `order_status`. Ghi một dòng RACI từ ownership, có đúng một A. Nếu làm S2, đối chiếu với datacontract-cli.

Nguồn số liệu: `results/ci/results.xml`, `results/ci/summary.json`, `contracts/ownership.yaml`.

Ba kết quả kiểm tra CI trong results/ci/summary.json và results/ci/results.xml gồm: ca minor_rename (1.4.0 → 1.5.0) bị BLOCK / BREAKING_REQUIRES_MAJOR (fixture_check = "SKIPPED"); ca major_unapproved (1.4.0 → 2.0.0, danh sách phê duyệt rỗng) bị BLOCK / MISSING_CONSUMER_APPROVAL (fixture_check = "SKIPPED"); và ca major_approved (1.4.0 → 2.0.0, có đủ phê duyệt gắn mã băm SHA-256 và migration) đạt PASS / MIGRATION_VERIFIED (fixture_check = "PASS"). Theo contracts/ownership.yaml, các vai trò quản trị gồm orders_owner, orders_steward, platform_custodian, privacy_officer và các consumer bắt buộc phê duyệt (approval_required: true) gồm revenue_dashboard, cancel_training_set, orders_agent.

## R4 · Lineage và độ phủ

Nêu run ID thật của `normalize_orders` và đường tới `serving.orders_agent/order_status`. Coverage 2/3 cho phép kết luận gì về view và cần sự kiện nào để xác nhận?

Nguồn số liệu: `results/lineage/deck/events.jsonl`, `results/lineage/deck/impact.json`, `results/lineage/full/impact.json`.

Trong results/lineage/deck/events.jsonl, lần chạy của job normalize_orders có runId = "7924f02e-8cad-5692-bb04-7b3993fccb16" với đầu vào bronze.order_events mang facet datasetVersion = "delta:14". Đường dẫn cấp cột tới view trong results/lineage/deck/impact.json là source.orders/status → bronze.order_events/after.status → silver.orders/status → serving.orders_agent/order_status. Ở ca deck, độ phủ đạt coverage = "2/3": truy vết từ bronze.order_events/after.status cho kết quả CONFIRMED_IMPACT, trong khi truy vết từ source.orders/status chỉ đạt POSSIBLE_IMPACT. Ở ca full (results/lineage/full/impact.json), việc bổ sung cặp sự kiện START và COMPLETE của job ingest_orders (runId = "9b7f7fdf-d7fc-4ad5-8d52-652cb5c1ad15") nâng độ phủ lên 3/3 và xác nhận CONFIRMED_IMPACT xuyên suốt từ nguồn tới view.

## R5 · Quyền đọc và lưu giữ

Đối chiếu một allow và một deny theo request ID. Nêu một ca detector báo nhầm hoặc bỏ sót, hoặc ghi rõ kết quả quan sát nếu không có lỗi. Nhãn hợp đồng bảo vệ gì khi detector bỏ sót? Dựa trên Luật 91/2025/QH15 và Nghị định 356/2025/NĐ-CP, trường nào cần bảo vệ, view đáp ứng đến đâu và đề xuất giữ quarantine bao lâu? Dẫn điều khoản theo [LEGAL_NOTES](../docs/LEGAL_NOTES.md).

Nguồn số liệu: `results/audit.jsonl`, `results/access.json`, `results/pii.json` (`errors`), `docs/LEGAL_NOTES.md`.

Theo results/audit.jsonl và results/access.json, yêu cầu req-01 (principal_id = "agent_north", action = "read", resource = "orders_agent", region = "NORTH") được quyết định ALLOW / ALLOW_REGION, thực thi 1 truy vấn SQL và trả về 1 dòng (trong đó email được che thành "n***@orders.invalid" và số điện thoại trong delivery_note được thay bằng [PHONE]); ngược lại, yêu cầu req-03 (agent_north yêu cầu vùng "SOUTH") bị từ chối với DENY / REGION_DENIED, trả 0 dòng và thực hiện 0 truy vấn SQL. Trong results/pii.json, bộ phát hiện đạt tp = 78, fp = 0, fn = 0, precision = 1.0, recall = 1.0 và errors = [] (không có lỗi trên tập kiểm thử công khai).
