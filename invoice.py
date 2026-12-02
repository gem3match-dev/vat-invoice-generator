"""
EU VAT 合规发票生成器

为什么做这个：
AliExpress 作为 marketplace 不开票，它给的文件只是 IOSS 增值税缴纳证明，
不含原始卖家的法定身份、VAT 号、逐项供货条件。
欧盟委员会对 VAT 发票有强制字段要求，缺一项就不能作为进项抵扣凭证。

这个工具做的事：
把订单信息填进去，输出一份满足 EU VAT 发票强制字段的 PDF。

强制字段（欧盟委员会 Taxation and Customs Union 规定）：
1. 唯一发票号
2. 开票日期
3. 供货/完成日期
4. 供应商完整名称、地址、VAT 号
5. 买方名称、地址、VAT 号（如已登记）
6. 商品描述、数量、单价（不含税）、税率、税额
7. 合计（不含税、税额、含税）
8. 适用免税或反向征收时的法律依据说明

用法：
    python invoice.py --config sample.json --out invoice.pdf
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)


def money(v) -> str:
    d = Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{d:,.2f}"


def register_fonts() -> tuple[str, str]:
    """优先用系统 CJK 字体，退化到 reportlab 内置的 CID 字体。

    注意：Windows 的 msyh.ttc / simsun.ttc 是 TrueType 集合（TTC），
    reportlab 的 TTFont 需要 subfontIndex 才能取到里面的字面，
    否则会静默失败或渲染成方块。
    """
    from reportlab.pdfbase.ttfonts import TTFont

    candidates = [
        (r"C:\Windows\Fonts\msyh.ttc", 0, r"C:\Windows\Fonts\msyhbd.ttc", 0, "MSYaHei"),
        (r"C:\Windows\Fonts\msyh.ttf", 0, r"C:\Windows\Fonts\msyhbd.ttf", 0, "MSYaHei"),
        (r"C:\Windows\Fonts\simsun.ttc", 0, r"C:\Windows\Fonts\simhei.ttf", 0, "SimSun"),
        (r"C:\Windows\Fonts\simhei.ttf", 0, r"C:\Windows\Fonts\simhei.ttf", 0, "SimHei"),
    ]

    for reg_path, reg_idx, bold_path, bold_idx, name in candidates:
        if not os.path.exists(reg_path):
            continue
        try:
            pdfmetrics.registerFont(TTFont(name, reg_path, subfontIndex=reg_idx))
            # 用同一字体做一次真实渲染校验，确认中文不是方块
            if not _font_has_cjk(name):
                continue
            if os.path.exists(bold_path):
                try:
                    pdfmetrics.registerFont(TTFont(name + "-Bold", bold_path, subfontIndex=bold_idx))
                    return name, name + "-Bold"
                except Exception:
                    pass
            return name, name
        except Exception:
            continue

    # 兜底：reportlab 自带 CID 字体，支持中文
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    return "STSong-Light", "STSong-Light"


def _font_has_cjk(font_name: str) -> bool:
    """检查字体是否真的覆盖 CJK 字符。"""
    try:
        face = pdfmetrics.getFont(font_name).face
        # reportlab 的 TTF face 有 charToGlyph 映射
        cmap = getattr(face, "charToGlyph", None)
        if not cmap:
            return True  # 无法判断时假定可用
        return 0x4E2D in cmap  # 「中」
    except Exception:
        return True



def build(config: dict, out_path: str) -> dict:
    font_regular, font_bold = register_fonts()
    global STYLE_H1, STYLE_CELL, STYLE_SMALL, STYLE_TINY
    STYLE_H1, STYLE_CELL, STYLE_SMALL, STYLE_TINY = _styles(font_regular, font_bold)

    supplier = config["supplier"]
    buyer = config["buyer"]
    inv = config["invoice"]
    items = config["items"]

    # ---- 计算 ----
    total_net = Decimal("0")
    total_tax = Decimal("0")
    rows = []
    for it in items:
        qty = Decimal(str(it["qty"]))
        unit = Decimal(str(it["unit_price"]))
        rate = Decimal(str(it.get("tax_rate", 0)))
        line_net = (qty * unit).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        line_tax = (line_net * rate / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_net += line_net
        total_tax += line_tax

        sku = it.get("sku", "")
        label = it.get("sku_label", "")
        desc = it["description"] + (f"\n{label}: {sku}" if sku and label else "")
        rows.append([str(int(qty)), Paragraph(desc, STYLE_CELL),
                     f"{rate}%", money(unit), money(line_net), money(line_tax)])

    total_gross = total_net + total_tax

    # ---- 文档 ----
    doc = SimpleDocTemplate(
        out_path, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=16 * mm, bottomMargin=16 * mm,
        title=f"Invoice {inv['number']}",
        author=supplier["name"],
    )

    story = []

    # 标题
    story.append(Paragraph(config.get("title", "VAT INVOICE"), STYLE_H1))
    story.append(Spacer(1, 4 * mm))

    # 供应商 / 买方 两栏
    def party_block(title: str, p: dict) -> list:
        lines = [f"<b>{title}</b>", p["name"]]
        if p.get("address"):
            for ln in p["address"]:
                lines.append(ln)
        if p.get("vat_id"):
            lines.append(f"VAT ID: {p['vat_id']}")
        if p.get("registration"):
            lines.append(f"Reg. No.: {p['registration']}")
        if p.get("email"):
            lines.append(p["email"])
        return [Paragraph("<br/>".join(lines), STYLE_CELL)]

    party_table = Table(
        [[party_block("SUPPLIER", supplier), party_block("BUYER", buyer)]],
        colWidths=[87 * mm, 87 * mm])
    party_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(party_table)
    story.append(Spacer(1, 6 * mm))

    # 发票元信息
    meta = [
        ["Invoice number", inv["number"], "Invoice date", inv["issue_date"]],
        ["Supply date", inv.get("supply_date", inv["issue_date"]),
         "Order reference", inv.get("order_ref", "—")],
        ["Currency", inv.get("currency", "EUR"),
         "Payment terms", inv.get("payment_terms", "—")],
    ]
    meta_rows = [[Paragraph(f"<b>{a}</b>", STYLE_CELL), Paragraph(str(b), STYLE_CELL),
                  Paragraph(f"<b>{c}</b>", STYLE_CELL), Paragraph(str(d), STYLE_CELL)]
                 for a, b, c, d in meta]
    meta_t = Table(meta_rows, colWidths=[34 * mm, 53 * mm, 34 * mm, 53 * mm])
    meta_t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d0d5dd")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(meta_t)
    story.append(Spacer(1, 6 * mm))

    # 明细表
    head = [Paragraph(f"<b>{h}</b>", STYLE_CELL) for h in
            ["Qty", "Description", "VAT rate", "Unit price (net)", "Net", "VAT"]]
    data = [head] + rows
    detail = Table(data, colWidths=[14 * mm, 74 * mm, 18 * mm, 28 * mm, 22 * mm, 18 * mm],
                   repeatRows=1)
    detail.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f7")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d0d5dd")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(detail)
    story.append(Spacer(1, 5 * mm))

    # 合计
    sums = [
        ["Total net", money(total_net)],
        ["Total VAT", money(total_tax)],
        ["Total due", money(total_gross)],
    ]
    sum_rows = [[Paragraph(f"<b>{k}</b>", STYLE_CELL), Paragraph(v, STYLE_CELL)] for k, v in sums]
    sum_t = Table(sum_rows, colWidths=[140 * mm, 34 * mm], hAlign="RIGHT")
    sum_t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d0d5dd")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#eef2f7")),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(sum_t)
    story.append(Spacer(1, 6 * mm))

    # 法律声明
    if config.get("notes"):
        story.append(Paragraph("<b>Notes</b>", STYLE_CELL))
        for n in config["notes"]:
            story.append(Paragraph(n, STYLE_SMALL))
        story.append(Spacer(1, 3 * mm))

    if config.get("reverse_charge"):
        story.append(Paragraph(
            "<b>Reverse charge</b> — VAT is accounted for by the recipient "
            "under Article 196 of Council Directive 2006/112/EC.", STYLE_SMALL))
        story.append(Spacer(1, 2 * mm))

    story.append(Paragraph(
        f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')} · "
        f"{config.get('generator', 'VAT Invoice Generator')}", STYLE_TINY))

    doc.build(story)

    return {
        "out": out_path,
        "invoice": inv["number"],
        "total_net": money(total_net),
        "total_vat": money(total_tax),
        "total_gross": money(total_gross),
        "items": len(items),
        "size_kb": round(os.path.getsize(out_path) / 1024, 1),
    }


# ---- 样式 ----
def _styles(font_regular: str, font_bold: str):
    base = getSampleStyleSheet()
    h1 = ParagraphStyle("H1", parent=base["Heading1"], fontSize=20,
                        spaceAfter=0, alignment=0, textColor=colors.HexColor("#111827"),
                        fontName=font_bold)
    cell = ParagraphStyle("Cell", parent=base["Normal"], fontSize=9, leading=12,
                          fontName=font_regular)
    small = ParagraphStyle("Small", parent=base["Normal"], fontSize=7.5, leading=10,
                           textColor=colors.HexColor("#4b5563"), fontName=font_regular)
    tiny = ParagraphStyle("Tiny", parent=base["Normal"], fontSize=6.5, leading=9,
                          textColor=colors.HexColor("#9ca3af"), fontName=font_regular)
    return h1, cell, small, tiny


def main():
    ap = argparse.ArgumentParser(description="生成 EU VAT 合规发票 PDF")
    ap.add_argument("--config", required=True, help="订单信息 JSON")
    ap.add_argument("--out", required=True, help="输出 PDF 路径")
    args = ap.parse_args()

    with open(args.config, encoding="utf-8") as f:
        cfg = json.load(f)

    result = build(cfg, args.out)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
