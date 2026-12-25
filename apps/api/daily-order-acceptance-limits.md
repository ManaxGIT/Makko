# Kế hoạch hạn mức nhận đơn đi chợ mỗi ngày

**Đề xuất bản đầu.** Người đi chợ có 2, 4 hoặc 6 lượt nhận đơn mỗi ngày, tùy số đơn đã hoàn thành và phản hồi của khách hàng. Áp dụng cho đơn nhờ đi chợ, qua cùng thao tác **Nhận đơn** từ Trang chủ hoặc Khám phá.

## Các mức đề xuất

| Lượt mỗi ngày | Đơn đã hoàn thành | Đánh giá tốt đã nhận | Tỷ lệ đánh giá tốt |
| ---: | ---: | ---: | ---: |
| 2 | Mức mặc định | — | — |
| 4 | Ít nhất 10 | Ít nhất 5 | Từ 80% |
| 6 | Ít nhất 30 | Ít nhất 15 | Từ 80% |

Tính mức cao nhất thỏa mọi điều kiện. Một đánh giá tốt là **4 hoặc 5 sao do khách đặt đơn gửi cho người đi chợ**. Tỷ lệ lấy số đánh giá tốt chia cho tổng số đánh giá người đó nhận từ khách của các đơn đã hoàn thành. Đơn hoàn thành mà khách bỏ qua đánh giá vẫn cộng vào số đơn hoàn thành. Dùng toàn bộ lịch sử đơn nhờ đi chợ còn lưu của tài khoản.

## Một lượt được tính như thế nào

- Một lần **nhận thành công** tính một lượt. Trả hoặc hủy đơn sau khi đã nhận vẫn giữ lượt đã dùng. Yêu cầu bị từ chối hoặc thao tác gửi lại trên lần nhận đã thành công không làm tăng số lượt.
- Ngày mới bắt đầu lúc **00:00 theo giờ Việt Nam** (`Asia/Ho_Chi_Minh`). Lượt tính vào ngày nhận. Đơn đang xử lý có thể tiếp tục sang ngày sau.
- Tính lại mức khi mở thông tin hạn mức và khi xác nhận nhận đơn. Nếu vừa đạt mức cao hơn, người đi chợ dùng ngay phần lượt tăng thêm trong ngày. Nếu tụt mức vì có đánh giá mới hoặc lịch sử được điều chỉnh, số lượt còn lại tối thiểu là 0. Các đơn đã nhận vẫn tiếp tục xử lý.

## Luồng trong ứng dụng

1. Trên chi tiết yêu cầu, cạnh nút **Nhận đơn**, hiển thị số lượt mà máy chủ trả về. Ví dụ **Hôm nay còn 1/4 lượt nhận đơn**.
2. Khi xác nhận, FastAPI gọi `accept_request`. PostgreSQL kiểm tra đơn còn khả dụng, tính mức hiện tại, rồi ghi nhận phân công và lượt sử dụng trong cùng giao dịch.
3. Khi hết lượt, chi tiết đơn vẫn xem được. Hiển thị thời điểm mở lại theo dữ liệu máy chủ, ví dụ **Đã dùng 4/4 lượt hôm nay. Có thể nhận tiếp từ 00:00 ngày mai**. Nếu thông tin trên app cũ hơn máy chủ, dùng hạn mức mới nhất từ phản hồi.
4. Mở mục **Đánh giá & uy tín** để xem tiến độ lên mức tiếp theo theo ba điều kiện trong bảng.

## Dữ liệu và triển khai sau khi duyệt

- **PostgreSQL.** Tận dụng `request_assignments` để đếm các lượt đi chợ đã hoàn thành, và `reviews` để tính đánh giá khách gửi cho người đi chợ của các đơn đó. Bổ sung bộ đếm nội bộ theo tài khoản và ngày. Bộ đếm chỉ giữ tổng lượt theo ngày, nên lượt đã dùng vẫn được ghi nhận ngay cả khi quản trị viên xóa vĩnh viễn dữ liệu một đơn.
- **Chống vượt hạn mức.** Giữ kiểm tra khả dụng trên bản ghi đơn và khóa bộ đếm của người đi chợ theo ngày. Hai thiết bị tranh lượt cuối của cùng một tài khoản sẽ chỉ nhận thành công một đơn. Nếu ghi phân công thất bại, giao dịch hoàn tác cả lượt dùng. Tính ngày máy chủ và thời điểm nhận từ cùng một mốc trong giao dịch.
- **FastAPI và mobile.** Cho app đọc hạn mức của tài khoản hiện tại qua FastAPI. Phản hồi cần đủ số lượt đã dùng, tổng hạn mức, số lượt còn và thời điểm qua ngày. Trả lý do có cấu trúc khi hết lượt để app phân biệt với đơn đã có người nhận. Khi nhận thành công hoặc gặp dữ liệu cũ, cập nhật từ kết quả máy chủ.
- **Ngày mở tính năng.** Khởi tạo số đã dùng của ngày hiện tại từ các lần nhận thành công đang có trước khi bật kiểm tra. Kiểm thử ở môi trường thử nghiệm trước khi bật cho người dùng thật.

## Ca kiểm chứng

| Dữ liệu giả lập | Kết quả mong đợi |
| --- | --- |
| Tài khoản mới, 0 đơn và 0 đánh giá | 2 lượt trong ngày |
| 12 đơn hoàn thành, 4/4 đánh giá tốt | 2 lượt vì chưa đủ 5 đánh giá tốt |
| 12 đơn hoàn thành, 5/6 đánh giá tốt | 4 lượt |
| 34 đơn hoàn thành, 15/20 đánh giá tốt | 2 lượt vì tỷ lệ tốt là 75% |
| 34 đơn hoàn thành, 17/20 đánh giá tốt | 6 lượt |
| Đã dùng 2/2 lượt rồi đủ điều kiện mức 4 | Còn 2 lượt trong ngày |
| Hai thiết bị cùng tranh lượt cuối | Một lượt và một phân công được ghi |
| Nhận rồi trả hoặc hủy đơn | Lượt đã dùng giữ nguyên |
| Gửi lại thao tác sau khi phản hồi bị mất | Tổng lượt giữ nguyên |
| Qua 00:00 giờ Việt Nam | Bắt đầu bộ đếm ngày mới, dùng mức đủ điều kiện hiện tại |

Duyệt phạm vi **đơn nhờ đi chợ**, các mốc **2/4/6** và quy tắc **trả hoặc hủy vẫn tính lượt** trước khi làm migration và thay đổi API.
