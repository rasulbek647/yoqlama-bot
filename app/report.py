"""Oylik Excel hisobot: kim qachon keldi, qachon ketdi, necha soat ishladi."""
import calendar
from datetime import date, datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import db

HEAD = PatternFill("solid", fgColor="1F3864")
CAME = PatternFill("solid", fgColor="C6EFCE")
NO_OUT = PatternFill("solid", fgColor="FFF2CC")
TODAY = PatternFill("solid", fgColor="DDEBF7")
THIN = Side(style="thin", color="999999")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WEEKDAYS = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]
MONTHS = ["", "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul",
          "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]


def _hours(rec) -> float:
    if not rec["in_time"] or not rec["out_time"]:
        return 0.0
    t1 = datetime.strptime(rec["in_time"], "%H:%M:%S")
    t2 = datetime.strptime(rec["out_time"], "%H:%M:%S")
    return max(0.0, (t2 - t1).total_seconds() / 3600)


def _freeze(ws, cell: str) -> None:
    """Sarlavha va ustunni qotiradi. Tanlangan katak qotirilmagan qismda bo'lishi shart —
    aks holda Excel oynani bo'lib, sarlavhani ikki marta ko'rsatadi."""
    from openpyxl.utils.cell import coordinate_from_string
    ws.freeze_panes = cell
    col, row = coordinate_from_string(cell)
    per_pane = {"topRight": f"{col}1", "bottomLeft": f"A{row}", "bottomRight": cell}
    for sel in ws.sheet_view.selection:
        c = per_pane.get(sel.pane, cell)
        sel.activeCell = c
        sel.sqref = c


def _head(ws, row: int, values: list[str]) -> None:
    for i, v in enumerate(values, 1):
        c = ws.cell(row=row, column=i, value=v)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BOX


def month_stats(year: int, month: int, today: date | None = None) -> list[dict]:
    """Har bir xodim bo'yicha oy statistikasi (Excel ham, Mini App hisoboti ham shundan foydalanadi).
    Bugungi kun hali tugamagani uchun «Ketdim» bosilmagan bo'lsa ham kamchilik hisoblanmaydi."""
    prefix = f"{year:04d}-{month:02d}"
    today_s = (today or date.today()).isoformat()
    staff = [s for s in db.list_staff() if s["status"] != "pending"]
    recs: dict[int, list] = {}
    for r in db.month_records(prefix):
        recs.setdefault(r["staff_id"], []).append(r)
    natija = []
    for s in staff:
        mine = sorted(recs.get(s["id"], []), key=lambda r: r["day"])
        full = [r for r in mine if r["out_time"]]
        total = sum(_hours(r) for r in full)
        open_past = [r for r in mine if not r["out_time"] and r["day"] < today_s]
        bugun = next((r for r in mine if r["day"] == today_s), None)
        natija.append({
            "id": s["id"], "ism": s["full_name"], "telefon": s["phone"] or "", "holat": s["status"],
            "kelgan": len(mine), "soat": round(total, 1),
            "ortacha": round(total / len(full), 1) if full else 0,
            "ketmagan": len(open_past),
            "bugun": {"keldi": bugun["in_time"][:5], "ketdi": (bugun["out_time"] or "")[:5] or None} if bugun else None,
            "kunlar": [{
                "sana": r["day"], "keldi": r["in_time"][:5], "ketdi": (r["out_time"] or "")[:5] or None,
                "soat": round(_hours(r), 1), "filial": r["branch_name"] or "",
            } for r in mine],
        })
    return natija


def build_month(year: int, month: int, today: date | None = None) -> tuple[bytes, str]:
    prefix = f"{year:04d}-{month:02d}"
    today = today or date.today()
    staff = [s for s in db.list_staff() if s["status"] != "pending"]
    stats = {x["id"]: x for x in month_stats(year, month, today)}
    recs = {(r["staff_id"], r["day"]): r for r in db.month_records(prefix)}
    days = [date(year, month, d) for d in range(1, calendar.monthrange(year, month)[1] + 1)]

    wb = Workbook()

    # ---- 1-varaq: Umumiy ----
    ws = wb.active
    ws.title = "Umumiy"
    ws["A1"] = f"Xodimlar yo'qlamasi — {MONTHS[month]} {year}"
    ws["A1"].font = Font(bold=True, size=14)
    ws.merge_cells("A1:G1")
    _head(ws, 3, ["№", "F.I.Sh", "Telefon", "Kelgan kunlar", "Jami ish soati",
                  "O'rtacha kunlik soat", "«Ketdim» bosilmagan kunlar"])
    for i, s in enumerate(staff, 1):
        st = stats[s["id"]]
        row = [i, s["full_name"], s["phone"] or "", st["kelgan"], st["soat"], st["ortacha"], st["ketmagan"]]
        for col, v in enumerate(row, 1):
            c = ws.cell(row=3 + i, column=col, value=v)
            c.border = BOX
            c.alignment = Alignment(horizontal="left" if col in (2, 3) else "center")
    for col, w in zip("ABCDEFG", [5, 30, 16, 12, 12, 13, 14]):
        ws.column_dimensions[col].width = w
    ws.row_dimensions[3].height = 32
    _freeze(ws, "C4")

    # ---- 2-varaq: Kunlik (har katakda: keldi / ketdi) ----
    wd = wb.create_sheet("Kunlik")
    wd["A1"] = f"Kunlik yo'qlama — {MONTHS[month]} {year}   (yuqorida — keldi, pastda — ketdi)"
    wd["A1"].font = Font(bold=True, size=14)
    _head(wd, 3, ["F.I.Sh"] + [f"{d.day}\n{WEEKDAYS[d.weekday()]}" for d in days])
    wd.row_dimensions[3].height = 32
    for i, s in enumerate(staff):
        row = 4 + i
        wd.cell(row=row, column=1, value=s["full_name"]).border = BOX
        for j, d in enumerate(days, 2):
            rec = recs.get((s["id"], d.isoformat()))
            cell = wd.cell(row=row, column=j)
            cell.border = BOX
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.font = Font(size=9)
            if rec:
                out = rec["out_time"][:5] if rec["out_time"] else "—"
                cell.value = f"{rec['in_time'][:5]}\n{out}"
                if rec["out_time"]:
                    cell.fill = CAME
                elif d == today:          # bugun — ish hali davom etmoqda
                    cell.fill = TODAY
                else:
                    cell.fill = NO_OUT
        wd.row_dimensions[row].height = 28
    wd.column_dimensions["A"].width = 28
    for j in range(2, len(days) + 2):
        wd.column_dimensions[get_column_letter(j)].width = 7
    _freeze(wd, "B4")
    legend = 5 + len(staff)
    wd.cell(row=legend, column=1, value="Keldi va ketdi").fill = CAME
    wd.cell(row=legend + 1, column=1, value="«Ketdim» bosilmagan").fill = NO_OUT
    wd.cell(row=legend + 2, column=1, value="Bugun (ish davom etmoqda)").fill = TODAY

    # ---- 3-varaq: Batafsil ro'yxat ----
    wl = wb.create_sheet("Ro'yxat")
    _head(wl, 1, ["Sana", "F.I.Sh", "Keldi", "Ketdi", "Soat", "Filial"])
    names = {s["id"]: s["full_name"] for s in db.list_staff()}
    r = 2
    for rec in db.month_records(prefix):
        vals = [rec["day"], names.get(rec["staff_id"], "?"), rec["in_time"][:5],
                rec["out_time"][:5] if rec["out_time"] else "", round(_hours(rec), 2) or "",
                rec["branch_name"] or ""]
        for col, v in enumerate(vals, 1):
            wl.cell(row=r, column=col, value=v).border = BOX
        r += 1
    for col, w in zip("ABCDEF", [12, 30, 8, 8, 8, 22]):
        wl.column_dimensions[col].width = w
    _freeze(wl, "A2")
    wl.auto_filter.ref = f"A1:F{max(r - 1, 1)}"

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"yoqlama_{prefix}.xlsx"
