import pytest

from videotrans.util.vi_tn import VietnameseNormalizer, number_to_words

norm = VietnameseNormalizer()


@pytest.mark.parametrize("n, expected", [
    (0, "không"), (5, "năm"), (10, "mười"), (11, "mười một"), (15, "mười lăm"),
    (20, "hai mươi"), (21, "hai mươi mốt"), (24, "hai mươi bốn"), (25, "hai mươi lăm"),
    (100, "một trăm"), (101, "một trăm linh một"), (105, "một trăm linh năm"),
    (110, "một trăm mười"), (115, "một trăm mười lăm"), (999, "chín trăm chín mươi chín"),
    (1000, "một nghìn"), (1005, "một nghìn không trăm linh năm"),
    (1050, "một nghìn không trăm năm mươi"), (2026, "hai nghìn không trăm hai mươi sáu"),
    (10000, "mười nghìn"), (1000000, "một triệu"), (1500000, "một triệu năm trăm nghìn"),
    (2000005, "hai triệu không trăm linh năm"), (1000000000, "một tỷ"),
    (3000000001, "ba tỷ không trăm linh một"),
])
def test_number_to_words(n, expected):
    assert number_to_words(n) == expected


@pytest.mark.parametrize("text, expected", [
    ("Có 3 con mèo", "Có ba con mèo"),
    ("1.000.000 người", "một triệu người"),
    ("1,000,000 người", "một triệu người"),
    ("tăng 3,5%", "tăng ba phẩy năm phần trăm"),
    ("tăng 3.5%", "tăng ba phẩy năm phần trăm"),
    ("số pi là 3,14", "số pi là ba phẩy mười bốn"),
    ("0,05", "không phẩy không năm"),
    ("giá 150.000đ", "giá một trăm năm mươi nghìn đồng"),
    ("giá 150.000 VND", "giá một trăm năm mươi nghìn đồng"),
    ("2,5 tỷ đồng", "hai phẩy năm tỷ đồng"),
    ("50k đ", "năm mươi nghìn đồng"),
    ("$5", "năm đô la"),
    ("$1.5", "một phẩy năm đô la"),
    ("£20", "hai mươi bảng Anh"),
    ("Ngày 28/11/2026", "Ngày hai mươi tám tháng mười một năm hai nghìn không trăm hai mươi sáu"),
    ("hạn chót 1/4", "hạn chót ngày một tháng tư"),
    ("tháng 4/2025", "tháng tư năm hai nghìn không trăm hai mươi lăm"),
    ("vào tháng 1", "vào tháng một"),
    ("lúc 14:30", "lúc mười bốn giờ ba mươi phút"),
    ("lúc 9h", "lúc chín giờ"),
    ("lúc 7h15", "lúc bảy giờ mười lăm phút"),
    ("chạy 5km", "chạy năm ki-lô-mét"),
    ("nặng 70 kg", "nặng bảy mươi ki-lô-gam"),
    ("30°C", "ba mươi độ C"),
    ("về thứ 1", "về thứ nhất"),
    ("thứ 4 tuần sau", "thứ tư tuần sau"),
    ("gọi 0912345678", "gọi không chín một hai ba bốn năm sáu bảy tám"),
    ("TP.HCM và HN", "Thành phố Hồ Chí Minh và Hà Nội"),
    ("táo, cam v.v.", "táo, cam vân vân"),
    ("nhiệt độ -5°C", "nhiệt độ âm năm độ C"),
    ("từ 10-20 người", "từ mười đến hai mươi người"),
    ("Không có số", "Không có số"),
])
def test_normalizer(text, expected):
    assert norm(text) == expected


def test_nfc():
    decomposed = "Việt Nam"
    assert norm(decomposed) == "Việt Nam"
