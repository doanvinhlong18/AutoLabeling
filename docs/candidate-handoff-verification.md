# Kiểm nhận bàn giao lexical trước annotation

Version: `candidate_handoff_inspection.v1`. Bước B0 chỉ kiểm integrity và lineage của published snapshot/run; không tạo nhãn hoặc duyệt policy.

## Input và cách chạy

```powershell
uv run --locked emlab inspect-handoff --snapshot-dir <published-baseline> --run-dir <published-lexical-run>
```

Hai thư mục phải riêng nhau, complete, không `.partial`. Snapshot có `manifest.json`, `catalog.sqlite3`, `query_selection.jsonl`; lexical run có manifest/lock, selection, candidates, bundles và directed hits theo lexical v2. Paths và artifacts bị kiểm confinement; mọi artifact đã khai trong run manifest đều phải đúng digest.

Inspector mở source catalog read-only, dùng SQLite tạm ở thư mục hệ thống để đối chiếu và tự xóa sau khi kết thúc. Không ghi vào source/run và không cần model/provider. CLI chỉ xuất counts/hashes/status hoặc lỗi tổng quát; không in record, scope ID, giá hay contact.

## Các điều kiện kiểm

- Snapshot manifest/catalog/query-selection hashes đúng lock của run; run lock đúng manifest, retrieval version được hỗ trợ.
- Pilot query IDs/positions/strata tồn tại trong query selection đã khóa, không duplicate.
- Candidate và bundle đủ schema frozen v0, cùng pair/snapshot/policy và luôn `unlabeled`; một unordered cross-company pair chỉ xuất hiện một lần.
- Từng bundle record khớp chính xác scope/hash/name/trusted unit/quality flags/evidence trong catalog. Unit untrusted vẫn không được biến thành evidence observed.
- Candidate/bundle/hit files bắt buộc có digest trong run manifest. Mỗi candidate có một hoặc hai retrieval directions hợp lệ; query nằm trong selection, rank/K/method/score direction đúng contract. Directed hits đối chiếu một-một với candidate provenance, không thiếu/duplicate; rank duy nhất và liên tục từ 1 trong từng query.
- Counts và no-hit rate trong manifest khớp artifacts; no-hit không được padding thành negative. Hashes được kiểm lại cuối quá trình để phát hiện thay đổi.

PASS là integrity/content reconciliation với nguồn đã khóa. Không tính lại BM25/RRF từ đầu, không xác minh người xuất manifest có thẩm quyền, không chứng minh candidate đúng về ngữ nghĩa hoặc đủ recall/coverage. Cần giữ manifest hash được nhận qua kênh tin cậy. Đánh giá quality vẫn `NOT_RUN` nếu chưa có independent human reference phù hợp.

## Pilot kỹ thuật riêng

`configs/baselines/catalog_handoff_pilot_v1.json` giới hạn baseline ở tối đa 100 queries, tối đa 20 mỗi stratum/company, seed 42. Lexical v2 dùng config sẵn có (hai kênh, top-50, RRF 60). Catalog index vẫn đọc toàn bộ accepted corpus; query budget nhỏ không biến thành full annotation pool.

Pilot dùng policy hiện tại ở chế độ retrieval-only/provisional, output tách raw, không có nhãn. Không thay `catalog_v0.json`, không tự duyệt guideline/policy hay gọi output pilot là D4 gold. Chỉ tạo annotation pool sau task/policy/sampling protocol đã được chốt ở B1/B2.

## Kiểm chứng

56 tests dùng fabricated catalog: published happy path/read-only, unsealed và re-sealed corruption, mất/duplicate rows, nested evidence drift, coordinated pair/bundle/rank drift, manifest digest omission, source/run mismatch, summary/provenance drift, incomplete/overlap roots và sanitized CLI errors. Không business records trong fixtures hoặc Git.
