"""Check closure against the immutable V3 identifiers and regenerate the local dashboard."""
import csv
import html
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
if not __debug__:
    raise RuntimeError('Assertions required')


def load(name, version="v4"):
    with (here.parent/version/(name+".csv")).open(encoding="utf8") as stream:
        return list(csv.DictReader(stream))


requirements = load("requirements")
orders = load("work-orders")
for name, rows, keys in [
    ("requirements", requirements, ("id", "requirement", "acceptance", "owner", "workstream")),
    ("work-orders", orders, ("id", "original_fixture", "original_command", "rollback", "depends")),
]:
    for old, row in zip(load(name, "v3"), rows, strict=True):
        assert all(old[key] == row[key] for key in keys)
        assert (here.parents[1]/row.get("v4_evidence", row["evidence"])).is_file()
original = [row for row in requirements if row["id"].startswith("R")]
assert len(original) == 71 and len(orders) == 20
assert [sum(r["status"] == s for r in original) for s in ("Verified","Partial","Blocked")] == [35,28,8]
assert [r["id"] for r in orders if r["status"] == "PASS"] == ["W00"]
page = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
<title>Vander / V4</title><style>
body{font:17px/1.5 system-ui;color:#123b33;background:#f6f8ef;max-width:64rem;margin:auto;padding:4vw}
header{padding:2rem;background:#07382e;color:white;border-radius:1rem}h1{line-height:1.1;color:#bef294}
summary,button,input{cursor:pointer;font:inherit;padding:.7rem}input{max-width:80%;cursor:text}
details{border-bottom:1px solid #aec3bb}p{padding-inline:.75rem}b{color:#a23708}button{float:right}
</style><header><button id=lang>العربية</button>VANDER / 04
<h1 id=heading>Trusted local development</h1><div id=counts>35 verified in scope · 28 partial · 8 blocked or deferred · 1/20 orders accepted · 11 gates on hold</div></header>
<p><input aria-label="Search / بحث" type=search id=q placeholder="W03 / R027"> <label><input id=openOnly type=checkbox> <span id=label>Open items only</span></label></p>
<main dir=ltr lang=en>"""
for row in orders + original:
    title = row.get("outcome", row.get("requirement"))
    detail = row.get("v4_implementation_and_integration", row.get("remaining"))
    criterion = row.get("original_fixture", row.get("acceptance"))
    code = row["id"] + " " + row.get("workstream","")
    status = row["status"]
    done = int(status in ("Verified","PASS"))
    page += f'<details data-done="{done}"><summary>{code} · <b>{status}</b> · {html.escape(title)}</summary>'
    page += f'<p>{html.escape(detail)}</p><p>Acceptance · {html.escape(criterion)}</p></details>'
page += """</main><script>
const el=id=>document.getElementById(id);
document.oninput=()=>document.querySelectorAll('details').forEach(d=>{
 d.hidden=(el('openOnly').checked && d.dataset.done==='1')||!d.textContent.toLowerCase().includes(el('q').value.toLowerCase())
});
const en=['Trusted local development',el('counts').textContent,'Open items only','العربية'];
const ar=['تطوير محلي لأحمال موثوقة','٣٥ بندًا تحقق ضمن نطاقه · ٢٨ جزئيًا · ٨ متوقفة أو مؤجلة · قُبل أمر عمل واحد من ٢٠ · ١١ بوابة معلّقة','البنود المفتوحة فقط','English'];
el('lang').onclick=()=>{
 const rtl=document.documentElement.lang==='en';
 document.documentElement.lang=rtl?'ar':'en'; document.documentElement.dir=rtl?'rtl':'ltr';
 ['heading','counts','label','lang'].forEach((id,i)=>el(id).textContent=(rtl?ar:en)[i])
}
</script></html>
"""
dest = here/"dashboard.html"
if "--build" in sys.argv:
    dest.write_bytes(page.encode())
assert dest.read_bytes() == page.encode()
print("71 original requirements + 10 inherited extensions, 20 unchanged fixtures, dashboard matches")
