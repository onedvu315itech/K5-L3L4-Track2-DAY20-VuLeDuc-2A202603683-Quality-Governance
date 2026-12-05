# Phản tư kỹ thuật

| Nội dung | Ghi nhận |
|---|---|
| Một quyết định kỹ thuật đã đổi sau phép kiểm. Ghi tên phép kiểm và thay đổi. | Sau phép kiểm test_allow_rows_masked_and_region_filtered, đã đổi biểu thức che email trong starter/sql/orders_agent.sql từ right(..., 3) sang left(c.email, 1) || '***@' || split_part(c.email, '@', 2); đồng thời sau phép kiểm test_envelope_error_codes, đã sửa starter/gates.py để đọc ingest_ts và ingest_id từ cấp ngoài của raw. |
| Một giới hạn còn lại và tình huống ảnh hưởng đến kết quả. | Hàm find_pii_spans chỉ nhận diện được EMAIL, PHONE và NATIONAL_ID theo mẫu định dạng cố định nên vẫn có thể bỏ sót họ tên hoặc địa chỉ đường phố viết tự do trong delivery_note. |
| Mức dùng AI theo RULES, công cụ và phần đã dùng nếu có, cùng cách tự kiểm. | Dùng để giải thích mục đích và hướng dẫn từng bước làm, kiểm tra giúp tiến độ CP |
