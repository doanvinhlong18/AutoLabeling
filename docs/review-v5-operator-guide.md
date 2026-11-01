# Duyệt kết quả V5 và job10k — SYS-06

Ngày **31/10/2026, Asia/Saigon — K39**. Đây là luồng **assisted review**:
nhãn LLM được hiển thị trước, người phải Agree hoặc Edit/Save. Không phải reference
gán mù; không phê duyệt gold khi hai model/hai người cùng nhãn.

**K46 — 01/11/2026:** active root chuyển sang `sonnet-labeler-job10k-v6` sau dọn
layout. Giữ nguyên 9.991 kết quả, 9 lỗi và 10.265 calls; không chạy model lại.
Hai ZIP K44 vẫn dùng được: packet origin/namespace giữ nguyên, archive được kế thừa.

**Cập nhật 01/11/2026 — K44:** đã xử lý frame 200 batches, có **9.991 cặp hợp lệ**,
còn **9 failed** (8 source_invalid, 1 usage_unavailable_or_invalid), không pending.
Hai gói riêng ở `artifacts/review-handoff-2026-11-01-k44/`: `son-reviewer-01.zip`
và `long-reviewer-02.zip`. Giải nén rồi mở index; backup checkpoint/submission/timing
cuối buổi. Hash/packet/isolation đã kiểm offline, không API mới. Phân bố nhãn máy:
551 match / 3.471 non_match / 5.969 unknown; chưa có human review hoặc gold.
Đây là catalog–catalog, chưa phải hóa đơn–danh mục đích của Long. Nên cùng xem
30–50 cặp trước khi duyệt toàn bộ để thống nhất phạm vi; không gọi mẫu assisted
là initial blind reference. Chín cặp lỗi và quota resolved còn cần xử lý riêng.

## Đầu ra đã nối

- Batch V5 độc lập tự xuất `reviewer-01.html`, `reviewer-02.html` và packet archive.
- Job10k tự xuất `run/review/index.html` sau mỗi lần run/pause hoàn tất; có thể
  export riêng trước khi gọi model. Job chưa chạy chỉ hiện pending, không giả nhãn.
- Index có số cặp đã có nhãn/pending/lỗi và tiến độ **đã import** của từng người;
  lọc theo batch, label, cause, flags, challenge, pending/errors.25 batch/trang.
- Mỗi form chỉ chứa phần có kết quả hợp lệ trong một batch≤100, hiện50 cặp.
  Không nhét tên/unit của toàn10k vào trang index hoặc render10k thẻ một lúc.
- Cờ unverified/contradiction, unit status và cause model tự khai tách với label;
  không tự đổi nhãn vì verifier/profile chưa hỗ trợ. Không yêu cầu model sinh prose.
- Agent nullable thật: reviewer off hiện **“Agent: chưa chạy”**, không copy label
  LLM thành Agent giả. Chưa mở advisory runtime SYS-03 trong luồng này.

## Lưu quyết định và chuyển máy

Mở đúng trang reviewer của mình. Chỉ Agree hoặc Edit/Save mới tăng tiến độ;
unknown cần reason hợp lệ, Hủy giữ nhãn đã lưu. Browser tự lưu nháp/timing5 giây.
Nháp đang làm và quyết định đã lưu khác nhau; chỉ quyết định đã lưu đi vào submission.

**Tải checkpoint** để backup nháp/timing, **Tải phần đã duyệt** để lấy submission,
**Xuất timing** để lưu số đo. Chọn file backup định kỳ là tùy chọn browser; nếu
không hỗ trợ thì vẫn tải checkpoint thủ công. Giữ origin localhost/port ổn định
để browser tìm lại localStorage; khi chuyển máy dùng checkpoint/restore.

Namespace bản lưu gắn origin manifest + full batch hash + execution + reviewer.
Resume bổ sung cặp giữ task IDs và các result hashes cũ. Packet mới vẫn archive
packet cũ; chỉ cho restore/import phiên bản tương thích, đúng reviewer và binding.
Thứ tự task trong checkpoint phải đúng subset của batch, không tráo vị trí.
Hai reviewer không dùng chung draft. Người mở browser mới có thể thấy lại quyết
định của **chính reviewer đó đã import**; bản nháp browser đang làm không bị ghi đè.
Đây là phân vai/draft, không phải hệ thống xác thực danh tính reviewer.

## Export và import cho job

Thay `<PIN>` bằng manifest SHA của job đã qua preflight. Các lệnh sau không gọi API:

**K46:** active job là continuation v6, pin
`df8973b22689e77782552078731211f42f5f5f13d8e3fbed451bbaaf5f7d30e7`.
Tại K41 kế thừa 5 kết quả máy và lịch sử 6 call của v2; số lượng hiện tại xem K44.
Packet origin giữ pin v2 để giữ draft và submission cũ; CLI luôn dùng pin v6.
Lệnh chạy/dừng tại [hướng dẫn checkpoint](labeling-provider-resilience.md).

```powershell
uv run --locked emlab export-labeling-job-review --job data/annotation/sonnet-labeler-job10k-v6 --manifest-pin <PIN>
uv run --locked emlab import-labeling-job-review --job data/annotation/sonnet-labeler-job10k-v6 --manifest-pin <PIN> --submission PATH_TO_REVIEW.json --timing PATH_TO_TIMING.json
uv run --locked emlab pack-labeling-job-review --job data/annotation/sonnet-labeler-job10k-v6 --manifest-pin <PIN> --reviewer reviewer-02 --output artifacts/long-review.zip
```

`--timing` tùy chọn. Import kiểm source/current result/policy/origin, người duyệt,
packet và timestamp; lỗi một phần thì không nhập nhãn một phần. Import trùng là
idempotent; bản cũ hơn không thay mới, timestamp bằng nhau mà nội dung khác bị chặn.
Không sửa nhãn máy hoặc gọi model khi import/re-export.

ZIP chỉ chứa trang/packet của reviewer đã chọn cùng index và bundle manifest.
Không gồm key, .env, SQLite hay source catalog ngoài evidence cần duyệt. Đây là
gói local để người dùng tự chuyển cho Long, chưa có hành động gửi file đi đâu.
Giải nén rồi mở index; browser-local progress có thể phụ thuộc vị trí/origin.
Localhost chỉ truy cập trên máy đang phục vụ, không tự là link cho Long ở máy khác.

Batch độc lập dùng `import-labeling-review --launch-config ... --submission ...`
và tùy chọn `--timing ...`; không dùng submission của job với launch batch khác.

## Phân biệt các trạng thái và tệp

| Phần | Nơi lưu | Ý nghĩa |
|---|---|---|
| Nhãn máy | `run/results/…`, ledger | Proposal/chosen label/verification và execution; không đổi khi người sửa |
| Packet | `run/review/batch-…/review-packets/HASH.json` | Evidence/result exposure đúng phiên bản, giữ cả archive cũ |
| Nháp browser | Namespace riêng của origin/batch/reviewer | Chưa là quyết định import; backup bằng checkpoint |
| Nhãn người | `run/review/human-revisions.json`, `human-latest.json`, SQLite | Giữ history, packet/result hashes và timestamp; không tự thành gold |
| Timing | JSON người tải, bảng `human_review_timings` | Sidecar được kiểm binding; observations, không chứng minh đã đọc hay nhãn đúng |
| Manifest người | `human-manifest.json` | Origin/policy/hash, adjudication `NOT_PERFORMED`, release `not_released` |

Adjudication/QA/release thuộc SYS-09; hiện không tạo file nhãn adjudicated giả.
Form assisted không có công tắc đổi thành blind sau khi đã thấy proposal.
Các form blind reference hiện có vẫn tách payload máy đúng dữ liệu; reference
mới và nhãn người thực tế thuộc SYS-04, chưa được tạo bằng việc chạy UI test.

## Kiểm nghiệm

Fake HTTP/fixture và Node harness kiểm Agree/Edit/Save, unknown reason, cancel,
backup/timing/restore, incremental packets, reviewer isolation và import replay/tamper.
Load test render đủ10k synthetic results thành200 batches/400 forms, import/replay
50 quyết định scripted mà không model-call mới. Đây là **SOFTWARE_FIXTURE_ONLY**.
Native browser kiểm demo riêng; screenshot và số đo test lưu trong artifacts/nhật ký.
Không dùng những thao tác này làm human reference hoặc báo cáo accuracy.

Code đổi làm setup implementation pins cũ hết hiệu lực. Tạo root/manifest mới;
không re-pin K37/K38 runs để vượt validation. Job chuẩn bị mới vẫn API0/pending,
chỉ có nhãn máy sau lần Live được chọn scope/budget phù hợp trong SYS-07.
