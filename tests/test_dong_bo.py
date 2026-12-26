"""Tự đồng bộ bản ghi mới (GPMT, hồ sơ lấy từ Data360X) khi ứng dụng khởi động — không ghi đè chỉnh sửa."""
from datetime import date

from gpmt.dich_vu import dong_bo_ban_ghi_moi
from gpmt.models import BaoCaoNhapLuu, Gpmt, HoSo


def test_dong_bo_nap_ban_ghi_moi_mot_lan(db, du_lieu_that):
    tb = dong_bo_ban_ghi_moi()
    assert tb
    gp = db.session.query(Gpmt).filter_by(so_hieu="3216/GPMT-UBND").one()
    assert gp.ngay_ky == date(2026, 9, 8) and gp.co_quan_cap == "UBND tỉnh Lào Cai" and gp.thoi_han_nam == 7
    assert gp.co_so.chu_the.ten == "Công ty cổ phần Khai thác và Chế biến kim loại Thủ Đô"
    ho_so = db.session.query(HoSo).all()
    assert len(ho_so) == 7  # 6 hồ sơ tháng 9 + 1 hồ sơ lượt quét 10/10/2026
    dtm = [h for h in ho_so if h.loai == "ĐTM"]
    assert len(dtm) == 1 and "753/QĐ-SNNMT" in dtm[0].qd_doan_kiem_tra_hoac_hoi_dong
    assert db.session.query(BaoCaoNhapLuu).filter_by(loai="dong-bo").count() == 1

    # Người dùng sửa trên web → lần khởi động sau KHÔNG ghi đè, không nhân bản
    gp.thoi_han_nam = 10
    ho_so[0].trang_thai = "Sở trình (tờ trình)"
    db.session.commit()
    assert dong_bo_ban_ghi_moi() == []
    db.session.expire_all()
    assert db.session.query(Gpmt).filter_by(so_hieu="3216/GPMT-UBND").one().thoi_han_nam == 10
    assert db.session.query(HoSo).count() == 7
    assert db.session.get(HoSo, ho_so[0].id).trang_thai == "Sở trình (tờ trình)"


def test_chua_nhap_so_thi_chua_dong_bo(db):
    assert dong_bo_ban_ghi_moi() == []
    assert db.session.query(Gpmt).count() == 0


def test_nhap_qd_dtm_tu_json(app, db):
    """QĐ phê duyệt ĐTM 3383/QĐ-UBND (văn bản đến Data360X) nạp được, chạy lại không sinh trùng."""
    from gpmt.dich_vu import THU_MUC_BAN_GHI
    from gpmt.models import Dtm
    from gpmt.nhap_ban_ghi import da_co, doc_tep_json, nhap_mot
    with app.app_context():
        ds = doc_tep_json(THU_MUC_BAN_GHI / "data360x_dtm_2026-09.json")
        for x in ds:
            nhap_mot(x)
        for x in ds:
            assert da_co(x)
            nhap_mot(x)
        d = db.session.query(Dtm).filter_by(so_qd="3383/QĐ-UBND").one()
        assert d.ngay_qd.isoformat() == "2026-09-18" and d.can_ra_soat
        assert d.co_so.chu_the.ten == "Công ty TNHH xuất nhập khẩu thương mại Giang Sơn"
        assert d.co_so.xa_phuong_moi == "Phường Âu Lâu"


def test_van_ban_den_2026_12_co_gp_dieu_chinh(db, du_lieu_that):
    """14 văn bản tháng 6-12/2026: GP điều chỉnh gắn đúng GP gốc mà KHÔNG làm GP gốc hết hiệu lực; GP cấp lại thì có."""
    from gpmt.models import Dtm
    from gpmt.trang_thai import BI_THAY_THE
    dong_bo_ban_ghi_moi()
    tim = lambda so: db.session.query(Gpmt).filter_by(so_hieu=so).one()  # noqa: E731
    yb, goc = tim("4332/GPMT-UBND"), tim("175/GPMT-BNNMT")
    assert yb.dieu_chinh_cho is goc and yb.thay_the is None and yb.co_so is goc.co_so and goc.trang_thai != BI_THAY_THE
    goc.thoi_han_nam = 7                                          # bản điều chỉnh theo thời hạn của GP gốc
    assert yb.ngay_het_han == date(2032, 6, 9) and yb.trang_thai == goc.trang_thai
    goc.thoi_han_nam = None
    bns, goc = tim("4027/GPMT-UBND"), tim("3010/GPMT-UBND")        # GP gốc chưa có trong sổ: tạo bản ghi tối thiểu, gắn cờ rà soát
    assert bns.dieu_chinh_cho is goc and goc.can_ra_soat and goc.co_so is bns.co_so and goc.ngay_ky == date(2023, 11, 23)
    vy = tim("2521/GPMT-UBND")
    assert vy.thoi_han_nam == 7 and vy.thay_the.so_hieu == "550/GPMT-UBND" and vy.thay_the.trang_thai == BI_THAY_THE
    assert {d.so_qd for d in db.session.query(Dtm)} >= {"3300/QĐ-UBND", "4727/QĐ-UBND", "2282/QĐ-UBND"}
    ybb, hs = tim("2538/GPMT-UBND"), tim("2507/GPMT-UBND")
    assert ybb.ngay_het_han == date(2031, 5, 3) and ybb.thoi_han_nam is None                  # Điều 3 ghi ngày cụ thể, theo giấy phép khai thác
    assert hs.thay_the.so_hieu == "41/GPMT-UBND" and hs.thay_the.trang_thai == BI_THAY_THE and hs.co_so is hs.thay_the.co_so
    so = db.session.query(Gpmt).count()
    assert dong_bo_ban_ghi_moi() == [] and db.session.query(Gpmt).count() == so


def test_ban_ghi_muc_luc_duoc_bo_sung_va_ho_so_duoc_khep(db, du_lieu_that):
    """Web đang có 3216 nhập từ mục lục: đồng bộ sau bổ sung nội dung đọc từ bản chữ; đã có người sửa trên web thì không đụng."""
    from gpmt.dich_vu import THU_MUC_BAN_GHI
    from gpmt.nhap_ban_ghi import da_co, doc_tep_json, nhap_mot
    for x in doc_tep_json(THU_MUC_BAN_GHI / "data360x_van-ban-den_2026-09.json"):
        nhap_mot(x)
    gp = db.session.query(Gpmt).filter_by(so_hieu="3216/GPMT-UBND").one()
    day_du = next(x for x in doc_tep_json(THU_MUC_BAN_GHI / "van-ban-den_2026-12.json") if x.get("so_hieu") == "3216/GPMT-UBND")
    assert gp.can_ra_soat and not da_co(day_du)
    gp.thoi_han_nam = 10
    db.session.flush()
    assert da_co(day_du)                                          # đã có người điền thời hạn trên web
    gp.thoi_han_nam = None
    dong_bo_ban_ghi_moi()
    db.session.expire_all()
    gp = db.session.query(Gpmt).filter_by(so_hieu="3216/GPMT-UBND").one()
    assert gp.thoi_han_nam == 7 and not gp.can_ra_soat and len(gp.xa_thai) == 3 and "Quý Xa" in gp.co_so.ten
    ho_so = {h.co_so.ten: h for h in db.session.query(HoSo)}
    qx, px = ho_so["Mỏ sắt Quý Xa"], ho_so["Dự án Đầu tư, xây dựng và kinh doanh HTKT KCN Phú Xuân 1"]
    assert qx.trang_thai == px.trang_thai == "Đã ký GP/QĐ" and qx.ket_qua_gpmt is gp and px.ket_qua_dtm.so_qd == "3300/QĐ-UBND"
    assert dong_bo_ban_ghi_moi() == []
