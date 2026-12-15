"""Test: in tem khi bấm QL-700 (tools/label_print.py + label_render.py). Không gọi máy in, không ghi Sheet.
Chạy: venv/bin/python tests/test_label_print.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from PIL import Image  # noqa: E402
import label_render  # noqa: E402
import label_print  # noqa: E402

label_print.health_log.ghi = lambda *a, **k: None  # test không ghi sổ trực ca thật
PRINT_REAL = label_print.print_records  # bản thật (các đoạn dưới thay bằng bản giả)

fails = []


def eq(name, got, want):
    if got != want:
        fails.append(name)
        print(f"❌ {name}: {got!r} != {want!r}")


# CODE128: mỗi ký tự 11 module, cộng start + check (11 mỗi cái) + stop 13
mods = label_render.code128_modules('TH2040D40')
eq('code128 tổng module', sum(int(m) for m in mods), 11 * (9 + 2) + 13)
eq('code128 số kiểm tra', (104 + sum((i + 1) * (ord(c) - 32) for i, c in enumerate('TH2040D40'))) % 103, 76)  # tính tay: (104 + 1002) % 103
eq('code128 ký hiệu kiểm tra nằm trước stop', mods[-13:-7], label_render.CODE128[76])
img = label_render.render_label({'Tên': 'Giày tây nam da bò TH2040D', 'Size Color': 'Đen (Size 40)', 'Code128': 'TH2040D40', 'Gía': '800.000 đ'}, 'Y3C')
eq('tem 62x29: ảnh 1-bit 696x271', (img.size, img.mode), ((696, 271), '1'))

COT = ['QR code', 'Tên', 'Màu', 'Size', 'Size Color', 'F6', 'Code128', 'Gía']


class FakeWS:
    """Tab in_tem_lenh giả: kho | lenh | ket_qua | cap_nhat."""
    def __init__(self):
        self.v = [['kho', 'lenh', 'ket_qua', 'cap_nhat'], ['15E', '', '', ''], ['Y3C', '', '', '']]

    def get_all_values(self):
        return [list(r) for r in self.v]

    def update_cells(self, cells):
        for c in cells:
            self.v[c.row - 1][c.col - 1] = c.value

    def kq(self, kho):
        r = next(x for x in self.v if x[0] == kho)
        return json.loads(r[2]) if r[2] else None

    def lenh(self, kho):
        return next(x for x in self.v if x[0] == kho)[1]


def job(kho='15E', luc=None, dong=(120,), so_tem=3):
    return json.dumps({'kho': kho, 'luc': luc or datetime.now().strftime('%Y-%m-%d %H:%M:%S'), 'dong': list(dong), 'so_tem': so_tem, 'cot': COT,
                       'tem': [['', 'Giày tây', 'Đen', '40', 'Đen (Size 40)', so_tem, 'TH2040D40', '800.000 đ']]})


calls = {'print': 0, 'mark': []}


def fake_print(ok, loi='', da_gui=None):
    def _p(records, kho, dry=False, **k):
        calls['print'] += 1
        return {'ok': ok, 'so_tem': sum(int(r['F6']) for r in records), 'loi': loi, 'da_gui': ok if da_gui is None else da_gui}
    return _p


label_print.mark_done = lambda rows, codes: calls['mark'].append((rows, sorted(codes))) or rows

from tools import web_commands  # noqa: E402
WEB = {'lay': {'ok': False, 'error': 'test: không gọi web thật'}, 'kq': []}
web_commands.in_tem = lambda act, timeout=10, **kw: WEB['lay'] if act == 'lay' else (WEB['kq'].append(kw) or {'ok': True, 'dong_da_danh_dau': []})
ws = FakeWS()

# 1. In được → đánh dấu đúng dòng, xoá lệnh, ket_qua ok
label_print.print_records = fake_print(True)
ws.v[1][1] = job()
label_print.poll_once(ws)
eq('in xong: đánh dấu + xoá lệnh', [ws.kq('15E')['ok'], ws.kq('15E')['so_tem_da_in'], ws.kq('15E')['dong_da_danh_dau'], ws.lenh('15E'), calls['mark'][-1]],
   [True, 3, [120], '', ([120], ['TH2040D40'])])

# 2. Không thấy máy in (chưa gửi) → không đánh dấu, giữ lệnh, ghi lỗi
n_mark = len(calls['mark'])
label_print.print_records = fake_print(False, label_print.ERR_HINT)
ws.v[2][1] = job('Y3C')
label_print.poll_once(ws)
eq('chưa tới máy in: giữ lệnh, không đánh dấu', [ws.kq('Y3C')['ok'], len(calls['mark']) == n_mark, bool(ws.lenh('Y3C')), 'Editor Lite' in ws.kq('Y3C')['loi']], [False, True, True, True])

# 3. Đã gửi rồi máy báo lỗi (hết giấy) → xoá lệnh (không in lặp), không đánh dấu
label_print.print_records = fake_print(False, 'máy in báo: hết giấy', da_gui=True)
label_print.poll_once(ws)
eq('lỗi sau khi gửi: xoá lệnh, không đánh dấu', [ws.lenh('Y3C'), len(calls['mark']) == n_mark], ['', True])

# 4. Lệnh quá 30 phút → bỏ, không in
n_print = calls['print']
ws.v[1][1] = job(luc=(datetime.now() - timedelta(minutes=45)).strftime('%Y-%m-%d %H:%M:%S'))
label_print.poll_once(ws)
eq('lệnh cũ → bỏ, không in', [ws.kq('15E')['ok'], calls['print'] == n_print, ws.lenh('15E')], [False, True, ''])

# 5. In bù: không có dòng NHAP → không đánh dấu
label_print.print_records = fake_print(True)
ws.v[1][1] = job(dong=())
label_print.poll_once(ws)
eq('in bù: in xong, không đánh dấu', [ws.kq('15E')['ok'], len(calls['mark']) == n_mark], [True, True])

# 6. Bot ghi lệnh mới trong lúc đang in → không xoá lệnh mới
newer = job(so_tem=1)
orig = label_print.process_job


def racing(lenh, dry=False):
    ws.v[1][1] = newer
    return orig(lenh, dry)


label_print.process_job = racing
ws.v[1][1] = job()
label_print.poll_once(ws)
label_print.process_job = orig
eq('lệnh mới đến giữa chừng → giữ lại', ws.lenh('15E'), newer)

# 7. Cắt cuối đợt: 1 lệnh, "cắt sau N tem" = N
from brother_ql.conversion import convert  # noqa: E402
imgs = [img] * 4
data = convert(qlr=label_print.batch_raster('QL-700', 4, False), images=imgs, label='62x29', rotate='0', cut=True)
eq('cắt cuối đợt: ESC i A 4, 1 lần kết thúc', [data.count(b'\x1biA\x04'), data.count(b'\x1biA\x01'), data.endswith(b'\x1a')], [4, 0, True])
data1 = convert(qlr=label_print.batch_raster('QL-700', 4, True), images=imgs, label='62x29', rotate='0', cut=True)
eq('cắt từng tem: ESC i A 1', data1.count(b'\x1biA\x01'), 4)

# Hàng đợi in tem của web (14/11): web giả, máy in giả — không gọi web / máy in thật
_env0 = web_commands._env
web_commands._env = lambda n: '' if n == 'DU_PHONG_CONG' else _env0(n)
WEB['lay'] = {'ok': True, 'du_phong': False, 'lenh': [{'id': 6, 'kho': '15E', 'lenh': job()}]}
eq('công tắc tắt → không gọi hàng đợi web', label_print.poll_web(), None)
web_commands._env = lambda n: '1' if n == 'DU_PHONG_CONG' else _env0(n)
mark0, print0 = len(calls['mark']), calls['print']
label_print.print_records = fake_print(True)
WEB['lay'] = {'ok': True, 'du_phong': False, 'lenh': [{'id': 7, 'kho': '15E', 'lenh': job(dong=('PN-1#2',))}]}
n = label_print.poll_web()
k = WEB['kq'][-1]
eq('web: in xong → báo kq (id, ok, ma_da_in, giu false), Mac không đánh dấu Sheet',
   [n, calls['print'] - print0, k['id'], k['ket_qua']['ok'], k['ma_da_in'], k['giu'], len(calls['mark']) - mark0, 'ma_da_in' in k['ket_qua']],
   [1, 1, 7, True, ['TH2040D40'], False, 0, False])
label_print.print_records = fake_print(False, 'Không thấy máy in', da_gui=False)
label_print.poll_web()
eq('web: chưa tới máy in → giu true (web giữ lệnh)', [WEB['kq'][-1]['giu'], WEB['kq'][-1]['ket_qua']['ok'], WEB['kq'][-1]['ma_da_in']], [True, False, []])
WEB['lay'] = {'ok': True, 'du_phong': True, 'lenh': [{'id': 8, 'kho': '15E', 'lenh': job()}]}
n0 = len(WEB['kq'])
eq('web Dự phòng → không lấy hàng đợi web (dùng tab)', [label_print.poll_web(), len(WEB['kq']) - n0], [None, 0])
WEB['lay'] = {'ok': False, 'error': 'web trả lỗi 404'}
eq('web lỗi / chưa có cổng → None (dùng tab)', label_print.poll_web(), None)
WEB['lay'] = {'ok': True, 'du_phong': False, 'lenh': [{'id': 9, 'kho': '15E', 'lenh': '{hỏng'}]}
label_print.poll_web()
eq('web: lệnh hỏng → báo lỗi, không giữ', [WEB['kq'][-1]['ket_qua']['ok'], WEB['kq'][-1]['giu'], 'lệnh in hỏng' in WEB['kq'][-1]['ket_qua']['loi']], [False, False, True])
WEB['lay'] = {'ok': True, 'du_phong': False, 'lenh': [{'id': 10, 'kho': '15E', 'lenh': job(luc=(datetime.now() - timedelta(minutes=45)).strftime('%Y-%m-%d %H:%M:%S'))}]}
p0 = calls['print']
label_print.poll_web()
eq('web: lệnh quá 30 phút → không in, kq ok false giu false (ra khỏi hàng)', [calls['print'] - p0, WEB['kq'][-1]['ket_qua']['ok'], WEB['kq'][-1]['giu']], [0, False, False])
WEB['lay'] = {'ok': False, 'error': 'test'}
web_commands._env = _env0

# 12/12 tem nhỏ 23×23 (DK-11221): mẫu riêng + kiểm khổ cuộn trước khi in (máy giả, không gửi máy thật)
REC23 = {'QR code': 'https://giayhainancy.vn/product/TH2040D?s=40', 'Code128': 'TH2040D40', 'F6': '2'}
im23 = label_render.render_label(REC23, '15E', '23x23')
eq('tem 23x23: ảnh 1-bit 240x202', (im23.size, im23.mode), ((240, 202), '1'))
qr_box = im23.crop((0, 0, 240, 176)).point(lambda v: 255 - v).getbbox()
eq('tem 23x23: QR 29 ô × 6 điểm, căn giữa, sát mép trên', qr_box, (33, 0, 207, 174))

# Mã dài: chữ dưới QR không đè QR (QR hết ở dòng 173), không tràn; đọc lại QR từ ảnh bằng bộ đọc có sẵn của macOS (CoreImage qua swiftc)
SWIFT_QR = '''import CoreImage
import Foundation
let det = CIDetector(ofType: CIDetectorTypeQRCode, context: nil, options: [CIDetectorAccuracy: CIDetectorAccuracyHigh])!
for p in CommandLine.arguments.dropFirst() {
  let img = CIImage(contentsOf: URL(fileURLWithPath: p))!
  print((det.features(in: img).first as? CIQRCodeFeature)?.messageString ?? "KHONG_DOC_DUOC")
}
'''
with tempfile.TemporaryDirectory() as tam:
    files, links = [], []
    for ma, size in [('SR005N', '38'), ('DHU14143D', '43'), ('KHOABAMNUT80M', '40'), ('MADAIQUA53BYTE-ABCDE', '40')]:
        link = f'https://giayhainancy.vn/product/{ma}?s={size}'
        im = label_render.render_label({'QR code': link, 'Code128': ma + size}, '', '23x23')
        day = 165 if len(link) > 53 else 174  # link dài → QR phiên bản 4, 5 điểm / ô
        o_qr = im.crop((0, 0, 240, 176)).point(lambda v: 255 - v).getbbox()
        eq(f'tem 23x23 {ma}{size}: QR {day} điểm, căn giữa', o_qr, ((240 - day) // 2, 0, (240 - day) // 2 + day, day))
        chu = im.crop((0, 176, 240, 202)).point(lambda v: 255 - v).getbbox()
        eq(f'tem 23x23 {ma}{size}: chữ cách QR, căn giữa, nằm trong tem',
           [chu[1] >= 4, chu[0] >= 2, chu[2] <= 238, abs(chu[0] - (240 - chu[2])) <= 4], [True] * 4)
        giay = Image.new('L', (272, 272), 255)  # cả miếng tem 23 mm: viền giấy trắng quanh vùng in
        giay.paste(im, (16, 40))
        files.append(os.path.join(tam, ma + '.png'))
        giay.save(files[-1])
        links.append(link)
    if shutil.which('swiftc'):
        src = os.path.join(tam, 'doc_qr.swift')
        with open(src, 'w') as f:
            f.write(SWIFT_QR)
        doc = os.path.join(tam, 'doc_qr')  # biên dịch rồi chạy: `swift file.swift` bản 5.4 truyền sai tham số
        subprocess.run(['swiftc', src, '-o', doc], check=True, capture_output=True, timeout=120)
        p = subprocess.run([doc] + files, capture_output=True, text=True, timeout=60)
        eq('tem 23x23: đọc lại QR từ ảnh ra đúng link', p.stdout.split() or p.stderr[-300:], links)
    else:
        print('(bỏ qua đọc lại QR: máy không có swiftc)')


def status(width, st=0x00):
    b = bytearray(32)
    b[0:3] = b'\x80\x20\x42'
    b[10], b[11], b[18], b[19] = width, 0x0B, st, 0x00
    return bytes(b)


class FakePrinter:
    def __init__(self, width):
        self.width, self.out, self.q = width, [], []

    def write(self, data):
        self.out.append(data)
        self.q.append(status(self.width) if data == label_print.STATUS_REQ else status(self.width, 0x01))  # 0x01 = in xong

    def read(self):
        return self.q.pop(0) if self.q else b''

    def dispose(self):
        pass


import brother_ql.backends.helpers as bqh  # noqa: E402
fp0, bf0 = label_print.find_printer, bqh.backend_factory
label_print.find_printer = lambda: 'usb://0x04f9:0x2042'
for may, giay, ok, n_ghi in [(62, '23x23', False, 1), (23, '62x29', False, 1), (23, '23x23', True, 2), (62, None, True, 2)]:
    fake = FakePrinter(may)
    bqh.backend_factory = lambda _b, f=fake: {'backend_class': lambda ident: f}
    r = PRINT_REAL([dict(REC23)], '15E', giay=giay)
    eq(f'máy lắp cuộn {may} · lệnh {giay}: ok {ok}, {n_ghi} lần ghi USB', [r['ok'], len(fake.out)], [ok, n_ghi])
    if ok:  # raster thật gửi máy: mỗi dòng 'g' 00 5A + 90 byte = 720 điểm, lật ngang
        i, dong = fake.out[1].index(b'g\x00\x5a'), 202 if giay else 271
        ras = Image.new('1', (720, dong))
        ras.frombytes(b''.join(fake.out[1][i + k * 93 + 3:i + k * 93 + 93] for k in range(dong)))
        box = ras.transpose(Image.FLIP_LEFT_RIGHT).getbbox()
        if giay:
            eq('23x23 raster: QR cột 457 → 631 (ô in 424 → 664, mép phải cách 56 điểm)', (box[0], box[2]), (424 + 33, 720 - 56 - 33))
        else:
            goc = label_render.render_label(REC23, '15E').point(lambda v: 255 - v).getbbox()
            eq('62x29 raster: giữ lề phải 12 điểm như thư viện', box, (goc[0] + 12, goc[1], goc[2] + 12, goc[3]))
    if not ok:
        eq(f'cuộn lệch ({may}/{giay}) → báo thay cuộn, không giữ lệnh', [r['loi'].startswith('Thay cuộn'), r.get('bo'), r.get('da_gui')],
           [True, True, None])
eq('lệnh 23x23 máy lắp 62 → chữ báo đúng', label_print.media_check(FakePrinter(62), '23x23'), 'Thay cuộn 23×23 (DK-11221) rồi bấm In lại')
eq('máy không trả trạng thái → in như cũ', label_print.media_check(type('S', (FakePrinter,), {'read': lambda self: b''})(62), '23x23', timeout=0.2), '')
label_print.find_printer, bqh.backend_factory = fp0, bf0
seen = {}
pr0 = label_print.print_records
label_print.print_records = lambda recs, kho, dry=False, giay=None, **k: (seen.update(giay=giay), {'ok': False, 'so_tem': 2, 'loi': 'Thay cuộn', 'bo': True})[1]
j23 = json.loads(job())
j23['giay'] = '23x23'
res, keep = label_print.process_job(json.dumps(j23), web=True)
eq('lệnh có giay → chuyển cho in; cuộn lệch → không giữ lệnh', [seen['giay'], res['ok'], keep], ['23x23', False, False])
label_print.print_records = pr0

if fails:
    sys.exit(1)
print("✅ test_label_print đạt")
