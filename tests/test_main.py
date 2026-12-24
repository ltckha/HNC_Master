"""Luật Mac (main.py) phải khớp web (luật 15). Không đọc / ghi Sheet, không gọi web. Chạy: venv/bin/python tests/test_main.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main  # noqa: E402

ok = fail = 0


def eq(name, got, want):
    global ok, fail
    if got == want:
        ok += 1
    else:
        fail += 1
        print(f"❌ {name}\n   got:  {got}\n   want: {want}")


# MISA nhập kho chờ hoá đơn — web misa_receipts.ts: MISA_WAIT_DAYS = 0, chờ khi ngày chứng từ > hôm nay − số ngày chờ
eq('MISA chờ HĐ: 0 ngày như web', main.MISA_WAIT_DAYS, 0)
eq('chưa HĐ, chứng từ hôm nay / hôm qua / 5 ngày trước → xuất ngay',
   [main.misa_cho_hoa_don('', 0), main.misa_cho_hoa_don('', 1), main.misa_cho_hoa_don('', 5)], [False, False, False])
eq('chưa HĐ, chứng từ ghi ngày mai → chờ', main.misa_cho_hoa_don('', -1), True)
eq('có số HĐ → không chờ; ngày không đọc được → không chờ', [main.misa_cho_hoa_don('0001234', -1), main.misa_cho_hoa_don('', None)], [False, False])
main.MISA_WAIT_DAYS = 3  # cùng phép so với web khi đặt lại số ngày (age < số ngày)
eq('đặt 3 ngày: tuổi 2 chờ, tuổi 3 xuất (như web hanCho)', [main.misa_cho_hoa_don('', 2), main.misa_cho_hoa_don('', 3)], [True, False])
main.MISA_WAIT_DAYS = 0

# Đăng mới sàn: bỏ mẫu đang ẩn trên web (web sanDu chỉ lấy products.visible = 1) — danh sách `an` từ /api/san/mac
eq('web gửi an → bỏ đúng các mã (chữ hoa, bỏ ô trống)', main.ma_an_web({'an': ['sr005n', ' DHU14143D ', '']}), {'SR005N', 'DHU14143D'})
eq('web chưa gửi an / web không trả lời → không bỏ mã nào', [main.ma_an_web({'bo_qua': {}}), main.ma_an_web(None)], [set(), set()])

print(f"{'✅' if not fail else '❌'} test_main {ok}/{ok + fail} ca đạt")
sys.exit(1 if fail else 0)
