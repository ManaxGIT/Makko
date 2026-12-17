# Quy trình huấn luyện mô hình gợi ý món ăn cho Makko

## 1. Bài toán và bản thử nghiệm

Đề xuất huấn luyện **mô hình xếp hạng công thức bằng Python và scikit-learn**. Người dùng nhập nguyên liệu có sẵn và có thể mô tả món mình muốn, như “món mặn, xào kiểu Việt” hoặc “món ngọt kiểu Hàn”. Mô hình chấm điểm từng công thức dựa trên cả nguyên liệu và phong cách. Kết quả thử nghiệm là tối đa ba món. Với mỗi món, trả công thức đầy đủ bằng tiếng Việt, gồm khẩu phần, thời gian nấu, định lượng từng nguyên liệu và hướng dẫn từng bước từ sơ chế đến hoàn thành. Kèm theo đó là nguyên liệu đã có và phần cần mua thêm. Bản đầu chạy trên CPU và đo chất lượng so với cách đếm nguyên liệu trùng.

Trong Makko, “Hôm nay ăn gì” hiện gọi Gemini qua `MealService`. API nhận `pantry`, `meal`, `people`, `budget`, `avoid` và `style`. Mỗi gợi ý có cả công thức để nấu và danh sách đi chợ. Nguyên liệu sẵn có giúp ưu tiên món, còn số người và ngân sách ảnh hưởng đến định lượng và phần cần mua. [Luồng hiện tại trong FastAPI](app/services/meals.py) · [Hợp đồng API](app/schemas/meals.py)

```mermaid
flowchart LR
    A["Kho công thức đã chuẩn hóa"] --> C["Tạo đặc trưng cho từng cặp"]
    B["Tình huống nguyên liệu và nhãn"] --> C
    C --> D["Huấn luyện và so với mốc"]
    D --> F["Xếp hạng công thức"]
    E["Nguyên liệu có sẵn và phong cách mong muốn"] --> F
    A --> F
    F --> G["Tối đa ba món kèm cách nấu và phần cần mua"]
```

## 2. Chuẩn bị dữ liệu

| Tệp đề xuất cho thí nghiệm | Nội dung |
| --- | --- |
| `recipes.jsonl` | Mỗi dòng là một công thức theo cấu trúc JSON đã minh họa với cơm chiên Wikibooks. Dùng `servings` cho khẩu phần gốc, `cooking_minutes` cho thời gian và `ingredients` cho danh sách có mã, tên hiển thị, lượng, đơn vị và vai trò. `steps` là mảng các bước nấu theo thứ tự. `source` ghi nguồn công thức, còn `flavor`, `technique`, `cuisine` lưu các nhãn phong cách. |
| `ingredient_aliases.csv` | Ánh xạ tên gọi sang mã nguyên liệu. Ví dụ `đậu hũ` và `đậu phụ` cùng về `dau_hu`. |
| `scenarios.jsonl` | Mỗi dòng có mã tình huống, mã nhóm, nguyên liệu người dùng có thể nhập và câu `style` nếu có. Lưu bối cảnh bữa ăn, số người hoặc giới hạn mua thêm khi dùng chúng để chấm. |
| `labels.csv` | Mỗi dòng là một cặp `scenario_id,recipe_id` kèm nhãn `relevant` và lý do ngắn. |

Ưu tiên công thức tự biên soạn hoặc có quyền sử dụng rõ ràng. Lưu nguồn và điều kiện sử dụng theo từng bộ dữ liệu. ViFoodRec có tên món, nguyên liệu, khẩu phần và cách nấu để tham khảo cách tổ chức dữ liệu. Xác minh quyền tái sử dụng từng nguồn trước khi đưa công thức của nguồn đó vào kho Makko. [Bài báo ViFoodRec](https://aclanthology.org/2024.paclic-1.4/) · [Dữ liệu của nhóm tác giả](https://github.com/QuocAn55/DS300/tree/main/Data)

| Nguồn | Ánh xạ về cấu trúc dùng chung |
| --- | --- |
| Wikibooks | `Servings` và `Time` thành `servings` và `cooking_minutes`. Mỗi mục trong `Ingredients` thành một phần tử của `ingredients`. Mỗi bước trong `Procedures` thành một phần tử của `steps`. |
| ViFoodRec | `serving_size` như “4 người” thành `servings: 4`. `cooking_time` thành `cooking_minutes`. Tách ô `ingredients` thành từng nguyên liệu và chia đoạn `cooking_method` thành các bước theo thứ tự. |
| COOKRCP01 | Tách `RCP_PARTS_DTLS` thành nguyên liệu có định lượng. Đọc khẩu phần nếu nguồn ghi rõ. Ghép các trường `MANUAL01` trở đi có nội dung vào `steps` bằng tiếng Việt và đối chiếu `RCP_WAY2` để gắn nhãn `technique`. |

Ví dụ, cơm chiên Wikibooks có `servings: 5` và `cooking_minutes: 30`. Khi người dùng chọn `people: 2`, lượng cơm 600 g trong bản gốc quy đổi thành 240 g. Nếu nguồn để trống lượng nguyên liệu, ghi `quantity: null` trong bản nháp chuẩn hóa. Rà lại nguyên liệu bắt buộc còn thiếu lượng trước khi dùng công thức để tính khẩu phần và danh sách mua. [Mẫu cơm chiên Wikibooks](https://en.wikibooks.org/wiki/Cookbook:Com_Chien_(Vietnamese_Fried_Rice)) · [Mẫu JSON COOKRCP01](https://openapi.foodsafetykorea.go.kr/api/sample/COOKRCP01/json/1/5)

Chuẩn hóa Unicode, chữ hoa/thường và khoảng trắng. Nhận diện cụm nguyên liệu cả cụm, như “nước mắm” và “cà chua”. Giữ tên hiển thị có dấu. Với tên nhập thiếu dấu hoặc có nhiều cách hiểu, chỉ ánh xạ tự động khi từ điển cho một kết quả rõ ràng. Giữ tên gốc để rà soát trường hợp chưa nhận diện. Gộp nguyên liệu trùng sau khi quy đổi được đơn vị bằng dữ liệu đã biết, chẳng hạn kg sang g.

Đánh dấu nguyên liệu chính, nguyên liệu phụ bắt buộc và nguyên liệu tùy chọn. Giữ riêng tên, lượng và đơn vị. Kiểm tra khẩu phần, thời gian, lượng dương và nguyên liệu cần cho các bước nấu. Gộp bản sao của cùng công thức và dùng chung mã nhóm cho những biến thể gần nhau.

Khi chọn nguồn, ưu tiên bản ghi có danh sách nguyên liệu định lượng và các bước nấu theo thứ tự. Giữ nguyên văn nguồn để đối chiếu. Với công thức tiếng Hàn, rà bản dịch tiếng Việt để bảo toàn trình tự, đơn vị, thời gian và nhiệt độ nếu nguồn có ghi. Chỉ đưa công thức có hướng dẫn đủ để nấu vào kho dùng thử.

Dùng cùng bộ nhãn cho công thức và cho câu nhập `style`. Ví dụ “món mặn, xào kiểu Việt” khớp nhóm vị `mặn`, cách nấu `xào` và nền ẩm thực `Việt`. “Món Hàn” chỉ xác định nền ẩm thực. Giữ giá trị chưa xác định nếu câu nhập mơ hồ.

Một dòng trong `recipes.jsonl` có thể biểu diễn món trứng xào cà chua như sau.

```json
{"recipe_id":"trung_xao_ca_chua_01","recipe_family":"trung_xao_ca_chua","title":"Trứng xào cà chua","servings":2,"cooking_minutes":12,"flavor":"mặn","technique":"xào","cuisine":"Việt","ingredients":[{"id":"trung_ga","name":"trứng gà","quantity":2,"unit":"quả","role":"main"},{"id":"ca_chua","name":"cà chua","quantity":180,"unit":"g","role":"main"},{"id":"hanh_la","name":"hành lá","quantity":10,"unit":"g","role":"required"},{"id":"dau_an","name":"dầu ăn","quantity":10,"unit":"ml","role":"required"}],"steps":["Rửa cà chua và hành lá. Cắt cà chua thành múi, thái nhỏ hành lá và đánh tan trứng.","Làm nóng dầu rồi xào cà chua đến khi mềm. Cho trứng vào đảo đến khi chín và rắc hành lá."],"source":"ví dụ tự soạn"}
```

## 3. Tạo tình huống và gắn nhãn

1. Bắt đầu với **20 công thức và 10 tình huống** để kiểm tra việc chuẩn hóa và phép tính nguyên liệu thiếu. Thử các giỏ ít đồ, các tên gọi vùng miền, tên viết thiếu dấu và giỏ chỉ có gia vị.
2. Khi cách tính đã ổn, mở rộng lên **khoảng 100 công thức, 50 tình huống phát triển và 20 tình huống kiểm thử viết riêng**. Đây là quy mô đề xuất để thử quy trình. Với mỗi tình huống phát triển, lấy khoảng 5–10 món gồm món khớp nhiều, món có vài nguyên liệu trùng nhưng thiếu nguyên liệu chính và món ít liên quan.
3. Chấm `1` cho món phù hợp với giỏ đồ, sở thích đã nêu và mức mua thêm của tình huống. Chấm `0` cho món ít phù hợp. Đưa vào cả món khớp nhiều nguyên liệu nhưng lệch phong cách và món đúng phong cách cần mua thêm. Nhiều món trong một tình huống có thể cùng đạt `1`. Với ca còn phân vân, lưu lý do và rà lại trước khi dùng nhãn. Xáo thứ tự ứng viên và ẩn điểm xếp hạng khi chấm để giảm thiên lệch theo vị trí.
4. Dùng các nhóm của tình huống phát triển để chia khoảng 80% huấn luyện và 20% chọn cấu hình. Mọi cặp của một tình huống và các phiên bản gần trùng của nó thuộc cùng một nhóm. Nếu tạo giỏ bằng cách lấy bớt thành phần của công thức, dùng nhóm công thức nguồn để gom các giỏ phát sinh. Giữ tập kiểm thử riêng đến khi đã chốt cách chuẩn hóa, đặc trưng và cấu hình. [Chia tập theo nhóm trong scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GroupShuffleSplit.html)

Ví dụ giỏ có **trứng gà, cà chua, hành lá và dầu ăn**, người dùng sẵn sàng mua thêm một nguyên liệu chính. Các dòng dưới minh họa nhãn do người chấm đặt trong tình huống này.

| Công thức ứng viên | Nguyên liệu bắt buộc đã khớp | Phần còn thiếu theo tên | Nhãn |
| --- | ---: | --- | ---: |
| Trứng xào cà chua | 4/4 | — | 1 |
| Đậu hũ sốt cà chua | 3/4 | Đậu hũ | 1 |
| Bò sốt vang | 1/5 | Thịt bò, khoai tây, cà rốt, rượu vang | 0 |

Tạo thêm các tình huống cùng giỏ nhưng đổi `style` và giữ chúng trong cùng một nhóm khi chia tập. Ví dụ, với trứng, cơm nguội và hành lá, cơm chiên trứng có thể xếp cao khi người dùng muốn “món chiên kiểu Việt”. Trứng hấp kiểu Hàn có thể xếp cao khi yêu cầu đổi thành “món hấp kiểu Hàn”, dù dùng ít nguyên liệu sẵn có hơn.

## 4. Xếp hạng và huấn luyện

### Cách xếp hạng làm mốc

Gọi `P` là tập mã nguyên liệu sẵn có và `R` là tập nguyên liệu bắt buộc của công thức. Tính `coverage = số phần tử chung của P và R / số phần tử của R`. Xếp giảm dần theo `coverage`. Khi bằng điểm, ưu tiên công thức thiếu ít nguyên liệu chính hơn, rồi sắp theo mã công thức để thứ tự ổn định. Dò toàn bộ kho với quy mô ban đầu và giữ lại `R trừ P` để giải thích những nguyên liệu còn thiếu theo tên.

### Mô hình học từ nhãn

Với mỗi cặp tình huống–công thức, tạo một hàng đặc trưng số theo thứ tự cố định.

| Đặc trưng | Cách tính |
| --- | --- |
| `coverage` | Tỷ lệ nguyên liệu bắt buộc có tên trong giỏ. |
| `main_coverage` | Tỷ lệ nguyên liệu chính có tên trong giỏ. Dùng 0 nếu công thức có tập nguyên liệu chính rỗng và đưa bản ghi đó vào danh sách rà soát. |
| `missing_main_count` | Số nguyên liệu chính vắng mặt. |
| `missing_required_count` | Số nguyên liệu bắt buộc vắng mặt. |
| `cooking_minutes` | Thời gian nấu lưu trong công thức. |
| `flavor_match`, `technique_match`, `cuisine_match` | Từng đặc trưng có giá trị 1 khi nhãn công thức khớp sở thích, −1 khi biết rõ là lệch và 0 khi thuộc tính chưa được nêu hoặc chưa xác định. |

Dùng chung hàm tạo đặc trưng khi huấn luyện và khi gợi ý. Mã tình huống, mã món và nhãn phục vụ việc ghép dữ liệu hoặc đo kết quả. Sau khi chia nhóm, xác nhận tập huấn luyện có cả hai nhãn rồi fit `StandardScaler` và `LogisticRegression` trong cùng một `Pipeline`. Thử `C=1.0` trước và chọn cấu hình trên tập validation. Xếp món theo điểm của nhãn `1`, với cùng quy tắc xử lý hòa điểm như cách làm mốc. [LogisticRegression](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.LogisticRegression.html) · [Tiền xử lý và rò rỉ dữ liệu](https://scikit-learn.org/stable/common_pitfalls.html)

```python
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ranker = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000))
ranker.fit(X_train, y_train)

positive_class = list(ranker.classes_).index(1)
ranking_scores = ranker.predict_proba(X_candidates)[:, positive_class]
```

`X_train` chứa một hàng cho mỗi cặp đã chấm trong tập train, `y_train` chứa nhãn 0/1 tương ứng và `X_candidates` chứa một hàng cho mỗi công thức ứng viên của giỏ cần gợi ý. Sau khi xếp hạng, dùng `recipe_id` để lấy công thức đã rà soát từ kho. Notebook hiển thị khẩu phần, định lượng, các bước nấu, nguyên liệu đã khớp và phần cần bổ sung. Khi giỏ chỉ có tên nguyên liệu, kết quả biểu thị mức khớp theo tên. Lượng còn thiếu chỉ tính được khi có lượng đang có và quy đổi được đơn vị.

## 5. Đo chất lượng trước khi tích hợp

Chạy các cách xếp hạng trên cùng tình huống, cùng kho công thức và cùng điều kiện lọc. Với tập kiểm thử, chốt cấu hình trước rồi gộp các món xuất hiện trong top 3 của từng cách. Chấm toàn bộ món trong tập gộp với thứ tự được xáo và ẩn nguồn dự đoán.

| Chỉ số | Cách đọc |
| --- | --- |
| **Precision@3** | Số món được chấm `1` trong ba vị trí đầu, chia cho 3 và lấy trung bình theo tình huống. Vị trí trống tính 0. Đây là chỉ số chính. |
| **Hit@3** | Tỷ lệ tình huống có ít nhất một món được chấm `1` trong ba vị trí đầu. |
| **Tỷ lệ đủ ba món** | Tỷ lệ tình huống nhận đủ ba lựa chọn trên nhóm ca có nhu cầu gợi ý. |
| **Vi phạm ràng buộc** | Đếm món vi phạm điều kiêng, ngân sách hoặc hợp đồng phản hồi trên các ca tích hợp có dữ liệu kiểm chứng. |

Ghi số tình huống bên cạnh kết quả và đọc các ca hai cách chênh nhau, nhất là ca ít đồ sẵn, nguyên liệu thiếu dấu và nguyên liệu chính dễ nhầm. So sánh thêm với cách làm mốc có ưu tiên số thuộc tính phong cách khớp trước khi xét tỷ lệ nguyên liệu. Kiểm tra các tình huống cùng giỏ nhưng khác phong cách, câu nhập chỉ nêu một thuộc tính và câu để trống phong cách. Nếu mô hình chỉ hơn nhờ vài ca, mở rộng bộ kiểm thử trước khi kết luận. Mốc đề xuất để thử tích hợp là mô hình cải thiện Precision@3 so với cách làm mốc và vượt qua bộ ca kiểm tra ràng buộc. Chạy các ca cố ý thiếu ứng viên hợp lệ để kiểm tra hành vi dự phòng.

Lưu báo cáo so sánh cùng phiên bản công thức, từ điển tên, thứ tự đặc trưng, danh sách nhóm trong từng tập, seed và phiên bản Python/scikit-learn. Lưu cả `Pipeline` để khi nạp lại có cùng phép chuẩn hóa và cùng điểm trên một giỏ mẫu. Nếu lưu bằng `joblib`, dùng tệp từ lần train đã kiểm soát và nạp trong môi trường có cùng phiên bản thư viện. [Lưu và nạp mô hình scikit-learn](https://scikit-learn.org/stable/model_persistence.html)

## 6. Tích hợp thử vào Makko

Thử mô hình trong `MealService` của FastAPI bằng dữ liệu mẫu. Dùng điểm xếp hạng để chọn công thức và dùng các bước dưới đây để tạo phản hồi theo `MealSuggestions`. [Endpoint gợi ý](app/api/v1/endpoints/meals.py) · [Schema công thức](app/schemas/recipes.py)

1. **Lọc điều kiêng và xác định ứng viên.** Đối chiếu `avoid` với mã nguyên liệu và thành phần đã biết của gia vị hoặc sản phẩm chế biến. Với yêu cầu kiêng còn mơ hồ hoặc thiếu dữ liệu đối chiếu, đánh dấu ca cần xác minh khi thử nghiệm. Dùng `meal` để ưu tiên bữa phù hợp và đọc ba thuộc tính phong cách từ trường văn bản `style` hiện có. Dùng các thuộc tính nhận diện được để xếp hạng cùng với nguyên liệu.
2. **Trả công thức và tính lượng mua.** Quy đổi lượng gốc theo `people / servings` cho các thành phần có thể nhân tỷ lệ. Điền toàn bộ lượng dùng vào `recipe.ingredients` và hướng dẫn nấu theo thứ tự vào `recipe.steps`. Rà lời hướng dẫn có định lượng gắn cứng để khớp với khẩu phần. Với nguyên liệu có lượng sẵn biết rõ, lượng thiếu là phần dương của lượng cần dùng trừ lượng sẵn sau khi quy đổi về cùng đơn vị. Với ca `pantry` chỉ có tên, mô phỏng cách luồng hiện tại bỏ nguyên liệu đã nêu khỏi danh sách mua và ghi trong fixture giả định có đủ lượng. `ingredients` ngoài cùng chứa lượng mua và ghi chú quy cách.
3. **Kiểm tra ngân sách theo lượng mua.** Dùng giá tham chiếu có đơn vị và quy cách. Nếu cần 80 g và một gói 200 g giá 15.000 đ trong dữ liệu mẫu, tính một gói và 15.000 đ vào tổng. Cộng tất cả phần phải mua để tạo `suggestedGoodsAmount`, tính riêng với phí đi chợ. Đánh dấu ca thiếu giá hoặc quy cách là chưa xác định được mức phù hợp với ngân sách.
4. **Chọn ba phương án và kiểm tra schema.** Chọn từ các ứng viên phù hợp, giữ ba tiêu đề khác nhau. Dùng bước chọn phương án đa dạng cho vị trí thứ ba “Thử điều mới”, dựa trên nhóm món, kỹ thuật nấu hoặc nền ẩm thực. Luồng đi chợ hiện yêu cầu mỗi phương án có ít nhất một nguyên liệu cần mua, tổng tiền hàng dương trong ngân sách và công thức đúng số người. Kết quả nấu được ngay từ giỏ vẫn có thể dùng để đánh giá mô hình offline. Khi thử nghiệm gặp lỗi nạp mô hình, thiếu ứng viên hoặc sai schema, dùng luồng gợi ý hiện hành làm dự phòng theo phương án tích hợp được duyệt. [Quy tắc gợi ý hiện tại](app/services/meals.py) · [Kiểm tra schema gợi ý](app/schemas/meals.py)

Kiểm thử bằng fixture và mock, gồm tên đồng nghĩa, giỏ rỗng, nguyên liệu có tên nhưng thiếu lượng, thành phần bị kiêng trong gia vị, gói mua làm vượt ngân sách, đổi khẩu phần, món trùng, thiếu ba phương án và lỗi nạp mô hình. Kiểm tra cả bước xem cách nấu và chuyển danh sách mua sang form tạo yêu cầu trên môi trường thử nghiệm. Đo thời gian phản hồi, tỷ lệ trả đủ ba món và tỷ lệ dùng dự phòng trước khi quyết định bật mô hình. [Bộ kiểm thử API hiện tại](tests/unit/test_meals.py) · [Hướng dẫn dự án về Google API và xác minh](../../AGENTS.md)

## 7. Mốc thực hiện

| Mốc | Kết quả để kiểm tra |
| --- | --- |
| Thử dữ liệu | Notebook chạy 20 công thức và 10 tình huống. Mỗi món trả về có định lượng, từng bước nấu và phần còn thiếu theo tên. |
| Huấn luyện lần đầu | Có bộ nhãn, cách chia nhóm tái lập được, cách xếp hạng làm mốc và mô hình nạp lại được. |
| Đánh giá | Có số đo trên tình huống giữ riêng, ví dụ lỗi cụ thể và quyết định dùng mô hình hay tiếp tục dùng cách làm mốc. |
| Tích hợp thử | FastAPI tạo được phản hồi đúng schema trên dữ liệu mẫu. Xem công thức và điền nguyên liệu vào form tạo yêu cầu được kiểm tra trên môi trường thử nghiệm. |
| Cập nhật mô hình | Dùng lỗi đã được kiểm tra để bổ sung công thức, tên đồng nghĩa hoặc nhãn. Mỗi phiên bản chạy lại bộ ca hồi quy. Khi nhãn của tập kiểm thử đã được dùng để chỉnh mô hình, dùng một tập giữ riêng mới cho lần đánh giá cuối. |
