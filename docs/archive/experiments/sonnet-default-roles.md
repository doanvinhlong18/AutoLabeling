# Mặc định Sonnet5.5 cho hai vai trò — 30/10/2026, K25

> **Lịch sử — K45, 01/11/2026:** launcher 40 và index Sonnet–Sonnet local đã
> được gỡ. Mặc định hai vai trò trong thí nghiệm này không có nghĩa Agent đã chạy
> ở job 10k; job active là labeler-only. Xem [hướng dẫn](../../labeling-provider-resilience.md).

Theo yêu cầu user, mặc định mới dùng `claude-sonnet-5-5` ở cả labeler và reviewer.
Đây là **một model được gọi trong hai vai trò**, không phải hai model đã được
huấn luyện khác nhau hoặc Agent có trí tuệ cao hơn vì tên gọi.

Giữ protocol minimal-review v4: nhiệm vụ, đầu vào, contract và controller tạo nên
khác biệt. Model giống nhau không làm quyền hạn giống nhau.

| Vai trò | Được làm | Giới hạn |
|---|---|---|
| LLM/annotator | Đề xuất3nhãn, reason/cause, discriminator refs; bổ sung claim có nguồn khi cần | Source/role/proof checks; không tự approve gold |
| Agent/reviewer | Thấy proposal, facts và controller flags; giữ hoặc patch decision, issue/ref, extractor_gap | Không tạo facts/value, không tự nâng lên match, không thay policy |
| Controller | Requirements/extraction, proof/role/scope gates, merge/revalidate patch, routing/budget/log | Không coi model đồng ý là gold hoặc tự thay human reference |

Tools vẫn0 ở cả hai vai trò. Agent không tự có web/catalog/shell/SQL vì dùng model
Sonnet. Nếu sau này cấp một tool có giới hạn cho reviewer, đó là thay đổi policy/
controller riêng và phải đo; không mở mặc định trong K25.

API_KEY_LLM vẫn cho annotator, API_KEY_AGENT vẫn cho Agent; không đổi sang chọn key
theo model name. Hai key có thể cùng model nhưng chi phí/usage vẫn được log theo
role, giữ cách user theo dõi tiền riêng. Cả hai key cần quyền Sonnet trước Live;
không đọc/in key hoặc tự sửa `.env`, không silent fallback nếu sai quyền/model.

## Đánh giá thiết kế

Hợp lý làm mặc định phát triển: giảm một yếu tố khác biệt khi đánh giá giá trị của
reviewer, không cần Opus để thể hiện khác biệt quyền hạn. So sánh hữu ích tiếp là
Sonnet-only với Sonnet+reviewer theo cùng policy/data, human reference và budget.

Tuy nhiên cùng model, cùng evidence và reviewer thấy proposal có thể dẫn đến lỗi
tương quan/anchoring. Hai lượt đồng ý không phải kiểm chứng độc lập. Reviewer chỉ
nên được gọi chọn lọc khi shadow audit đạt gate; hiện vẫn shadow all-proposals.
Không suy accuracy/tốc độ/giá mới từ các số Sonnet–Opus hoặc Haiku–Sonnet trước.

Không phải Agent chỉ đổi tên prompt: contract/controller phải thật sự chặn các
hành động không được cấp. V4 đã có patch allowlist, denied match-upgrade, role/proof
gates và audit; model vẫn có thể sai trong phần controller chưa xác minh được.

## Cấu hình và chạy

Preset mới: `configs/annotation/optimized_sonnet_sonnet_minimal.v4.json`.
Index mặc định: `configs/annotation/sonnet_default_launches.v1.json`;3 jobs riêng
smoke/R1/R2 trên đúng40, không tự nối lượt. Các presets cũ còn để đối chiếu, không
sửa model IDs/hashes của artifacts đã đo. Minimal config default agent đổi Sonnet;
legacy configv1/v2/v3 giữ defaults cũ để không làm sai lịch sử.

`Run-Optimized40.ps1` mặc định SonnetSonnet. Kiểm offline:

```powershell
.\scripts\Run-Optimized40.ps1
.\scripts\Run-Optimized40.ps1 -Smoke
```

Không Live thì không network/key read. Chỉ khi user yêu cầu test trả phí mới dùng
`-Live`, smoke trước rồi xem report/bill trước run40. Caps512/768, shared retry1,
tools0/steps1/workers4, scope/router shadow giữ nguyên. Chưa có model call của
preset mới nên chưa xác nhận key entitlements/nhãn/tiền/độ trễ.

Tạo lại setup trên root/index mới sau đổi code:

```powershell
uv run --locked emlab prepare-optimized40 --sonnet-default --output <fresh-root> --index <fresh-index>
```

Các index/pin trước K25 giữ để đọc/audit; runtime hash đổi nên không dùng checkpoint
cũ với code mới. Không sửa pin để bỏ qua kiểm tra hoặc biến resume thành repetition.

Kiểm bằng fabricated fixtures:3 jobs khác execution ID,0 provider/env access khi
prepare/preflight; cùng Sonnet nhưng HTTP key chọn đúng role; controller vẫn giữ
v4 rights/gates. Fullsuite/preflight kết thúc ghi trong checklist/journal K25.

Kiểm cuối: focused36 PASS13,16s, full1068 PASS/1 Windows symlink skip132,34s,
Ruff195 files/PS AST/default preflight PASS. SonnetSonnet smoke/R1/R2 mới không
có ledger/API; không kiểm key thật hoặc suy giá SS từ giá hai model pair cũ.
