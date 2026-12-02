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


def _head(ws, row: int, values: list[str]) -> None:
    for i, v in enumerate(values, 1):
        c = ws.cell(row=row, column=i, value=v)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BOX


def build_month(year: int, month: int, today: date | None = None) -> tuple[bytes, str]:
    prefix = f"{year:04d}-{month:02d}"
    staff = [s for s in db.list_staff() if s["status"] != "pending"]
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
        mine = [recs[(s["id"], d.isoformat())] for d in days if (s["id"], d.isoformat()) in recs]
        total = sum(_hours(x) for x in mine)
        full_days = [x for x in mine if x["out_time"]]
        row = [i, s["full_name"], s["phone"] or "", len(mine), round(total, 1),
               round(total / len(full_days), 1) if full_days else 0,
               len(mine) - len(full_days)]
        for col, v in enumerate(row, 1):
            c = ws.cell(row=3 + i, column=col, value=v)
            c.border = BOX
            c.alignment = Alignment(horizontal="left" if col in (2, 3) else "center")
    for col, w in zip("ABCDEFG", [5, 30, 16, 12, 12, 13, 14]):
        ws.column_dimensions[col].width = w
    ws.row_dimensions[3].height = 32
    ws.freeze_panes = "C4"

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
                cell.fill = CAME if rec["out_time"] else NO_OUT
        wd.row_dimensions[row].height = 28
    wd.column_dimensions["A"].width = 28
    for j in range(2, len(days) + 2):
        wd.column_dimensions[get_column_letter(j)].width = 7
    wd.freeze_panes = "B4"
    legend = 5 + len(staff)
    wd.cell(row=legend, column=1, value="Keldi va ketdi").fill = CAME
    wd.cell(row=legend + 1, column=1, value="«Ketdim» bosilmagan").fill = NO_OUT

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
    wl.freeze_panes = "A2"
    wl.auto_filter.ref = f"A1:F{max(r - 1, 1)}"

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"yoqlama_{prefix}.xlsx"
