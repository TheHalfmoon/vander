"""Rebuild with --build <implementation commit>. Otherwise compare every byte."""
import csv
import html
import io
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
base = here.parent / 'v4'
build = '--build' in sys.argv
rev = sys.argv[-1] if build else (here/'implementation.sha').read_text().strip()
assert subprocess.check_output(['git','rev-parse',rev+'^{commit}'],cwd=here,text=True).strip()==rev


def save(name, body):
    dest = here/name
    if build:
        dest.write_bytes(body.encode())
    assert dest.read_bytes()==body.encode(),name


def table(name, rows):
    s = io.StringIO()
    w = csv.DictWriter(s,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    save(name,s.getvalue())


def read(name):
    return list(csv.DictReader((base/name).read_text('utf8').splitlines()))


# Evidence, observed behavior, remaining change and regression to add.
entries = """023 distribution/manage.py|CycloneDX file inventory|Bind each nested VMM and guest dependency to source rights|unlicensed nested binary
024 distribution/test_cell.py|Pinned bootstrap origins|Instrument adjacent-release migrations and telemetry|unexpected destination
027 engineering/v6/pg_crash.py|Two SIGKILL boundaries and scoped reads after rollback drill|Authorize worker writes with reversible project policies and independent termination witness|foreign claim and stale settlement across failover
028 control/test_wire.py|Generated contract and bounded client retries|Exercise live schema parity under transport cancellation across all clients|mid-stream disconnect at deadline
029 enterprise/test_oidc.py|Enrolled SQLite owner MFA and revoked replay|Require enrollment for hosted use and transactional IdP membership on PG|disable racing PG issue on another host
030 control/test_microvm.py|One host admission and checkpoint failure|Separate guardian and authenticated guest fencing|lost launch ACK across controller reboot
031 engineering/v6/performance.md|Stage and CPU profiles|Compare equivalent native workloads under ADR 5 economics|six-month sensitivity reversal
032 engineering/v6/ledger.md|Caller-owned Go PG reservation|Attach renewable grants to authenticated outbox transactions|period rollover during grant loss
033 control/test_recovery.py|Preserved settlement and replay|Reconcile independent meter and processor records|duplicate refund after partition
036 lab/test_account.py|Delegated scope measurements|Sign durable intervals outside worker authority|observer dies before close
037 control/test_microvm.py|Automatic local pause and command wake|Persist background leases and authenticated portable snapshots|wake after controller loss
038 lab/test_cell.py|Pair validation before restore|Implement encrypted retention and deletion receipts|restore revoked key
039 engineering/v6/jailer.md|Real jailer refusal and PG scoped read checks|Execute privileged jailer with isolated tenant principals|invalid IO or tenant policy denies boot
040 edge/test_policy.py|Offline destination rules|Apply rules in real network namespace with pinned DNS|rebinding and metadata denial
041 edge/test_vm_gateway.py|Scoped local preview checked before response|Mediate guest streams and ephemeral delivery|revoke in mid-stream
042 edge/test_policy.py|Local deny rules|Integrate abuse case workflow and independent stop confirmation|failed emergency confirmation
045 control/test_pty.py|Restricted PTY and timed live cursor retirement|Connect authorized interactive SDK input to guest sessions|disconnect during prompt
046 clients/test_clients.py|Bounded SDK tools|Install signed package catalog and Node guest|foreign package signature
048 commercial/test_webhook.py|Synthetic authenticated events|Reconcile provider sandbox disputes and consent|chargeback after refund
049 interactive/live_check.py|Local Chromium session|Persist guest recording with encryption|expiry during replay
050 interactive/test_desktop.py|Private Xvfb consent session|Connect mediated guest desktop and takeover audit|second simultaneous controller
051 control/test_microvm.py|Real parent child divergence and GC|Support independent sibling fanout and secure disposal|cancel during second sibling restore
052 builds/test_policy.py|Build admission rules|Create isolated builder and mount verified volumes|cross-project volume substitution
053 lab/test_pre_stage.py|One expiring preparation slot|Coordinate fair multi-host placement and reserves|simultaneous last slot claims
054 runtime/test_coordinator.py|Local reconciliation|Add signed fleet fence and rollback|loss during drain
055 enterprise/test_provider.py|Signed BYOC rehearsal and local OIDC|Connect provider and delegated offline trust updates|expired disconnected root
056 distribution/accept_vm.py|Drained signed backup upgrade restore|Enforce monotonic deletion ledger on restore|resurrection from old backup
066 distribution/test_release.py|Archive and signature checks|Automate incident and patch evidence|revoked signing root
069 web/check_overview.py|Bilingual console|Isolate GPU and OS profiles behind admission|unsupported target and region
071 migration/test_sdk.py|Pinned E2B and Daytona wire capture with simulator replay|Verify complete supported SDK lifecycle against running service|unsupported mapping charges nothing"""
gaps = {'R'+s[:3]:s[4:].split('|') for s in entries.splitlines()}
orders = read('work-orders.csv')
requirements = read('requirements.csv')
original = [r for r in requirements if r['id'].startswith('R')]
assert [r['id'] for r in original]==[f'R{i:03}' for i in range(1,72)]
assert [r['id'] for r in orders]==[f'W{i:02}' for i in range(20)]
assert len(requirements)==81 and len(gaps)==30
assert set(gaps)=={r['id'] for r in original if r['blocker']=='engineering'}
save('implementation.sha',rev+'\n')
contexts = """023 distribution/test_release.py|offline archive|redistribution grants
024 distribution/test_cell.py|adjacent signed archives|approved domain inventory
027 engineering/v6/pg_crash.py|PG18 and pinned V3|independent witness host
028 control/test_wire.py|Python jsonschema and Node 24|none for local parity
029 enterprise/test_oidc.py|SQLite and PG18 replicas|managed identity tenant
030 control/test_microvm.py|KVM systemd scopes|dedicated fence authority
031 engineering/v6/bench.py|matched native Linux builds|representative demand
032 ledger/go-check.sh|Go and PG18|funded processor sandbox
033 control/test_recovery.py|journal and synthetic dispatcher|independent processor records
036 lab/test_account.py|delegated cgroup v2|trusted observer
037 control/test_microvm.py|trusted VM with idle policy|durable storage
038 lab/test_cell.py|KVM and encrypted snapshot target|managed key custody
039 runtime/jailer_test.py|privileged Linux with delegated IO|authorized host
040 edge/test_policy.py|network namespace and DNS fixture|approved egress
041 edge/test_vm_gateway.py|KVM local gateway|trusted ingress
042 edge/test_policy.py|offline incident harness|abuse operations owner
045 control/test_pty.py|Linux Bubblewrap PTY|none for local client
046 clients/test_clients.py|Python Node and MCP|package redistribution rights
048 commercial/test_webhook.py|synthetic payment events|provider sandbox approval
049 interactive/live_check.py|Edge and Playwright|recording consent
050 interactive/test_desktop.py|Ubuntu Xvfb|remote access approval
051 control/test_microvm.py|KVM and two slots|larger host for density
052 builds/test_policy.py|isolated Linux builder|registry trust roots
053 lab/test_pre_stage.py|Linux prepared worker|multiple hosts
054 runtime/test_coordinator.py|fault-injected coordinator|separate fleet nodes
055 enterprise/test_provider.py|signed provider rehearsal|provider account and IdP
056 distribution/accept_vm.py|drained signed VM install|independent backup custody
066 distribution/test_release.py|signed offline archive|incident sign-off
069 web/check_overview.py|Edge bilingual UI only|GPU hardware and jurisdiction review
071 migration/test_sdk.py|Ubuntu Bubblewrap pinned SDK cache|none for synthetic recapture"""
profiles={s[:3]:s[4:].split('|') for s in contexts.splitlines()}
assert len(profiles)==30
closure=[]
for r in requirements:
    active = r['id'] in gaps
    evidence, observed, change, negative = gaps.get(r['id'],[r['v4_evidence'],'Inherited scope',r['remaining'],r['acceptance']])
    w = orders[int(r['workstream'][1:])] if active else None
    if active:
        tests,environment,external=profiles[r['id'][1:]]
        for path in [tests,evidence]:
            assert (here.parents[1]/path).is_file(),path
    r.update(v5_status=r['status'],implementation_sha=rev,v6_evidence=evidence,
             observed=observed,missing_implementation=change,missing_integration=r['integration']+' / '+change,
             missing_test=negative,required_environment=environment if w else r['dependency'],
             external_dependency=external if w else r['prior_blocker'],
             decision='PARTIAL ENGINEERING' if active else r['status'])
    if active:
        assert w['id']==r['workstream']
        closure.append(dict(r,original_fixture=w['original_fixture'],required_change=change,
                            current_status='OPEN',existing_tests=tests,execution_owner=r['owner']))
table('requirements.csv',requirements)
table('closure.csv',closure)
for w in orders:
    done=w['id']=='W00'
    children=[r for r in closure if r['workstream']==w['id']]
    progress=' / '.join(r['id']+' '+r['observed'] for r in children) or w['v4_implementation_and_integration']
    gaps_left=' / '.join(r['missing_implementation'] for r in children) or w['outstanding_test_and_integration']
    state='ACCEPTED' if done else 'PARTIAL ENGINEERING'
    neg={'W00':'PASS docs/vander/corruption.py','W03':'Local scope / control/test_replica.py and control/test_wire.py',
         'W07':'Local scope / control/test_microvm.py low storage','W08':'Local scope / edge/test_vm_gateway.py revoke',
         'W09':'Local scope / control/test_pty.py denial','W15':'Local scope / distribution/accept_vm.py replay',
         'W19':'Synthetic denial / migration/test_sdk.py'}
    recovery={'W00':'Clean rerun / docs/vander/verify.py','W03':'Local rollback / engineering/v6/pg_cutover.py and pg_crash.py',
              'W07':'Local wake / control/test_microvm.py','W12':'Local reclamation / engineering/v6/guest_checks.py',
              'W15':'Local return / distribution/accept_vm.py'}
    probes = ' / '.join(sorted(set(c['existing_tests'] for c in children)))
    if w['id']=='W19':
        probes+=' / python3 -B -m migration.sdk_check ../sdk6'
    w.update(implementation=state+' / '+progress,integration=('Planning baseline reproduced' if done else 'Remaining / '+gaps_left),
             automated=('PASS / ' if done else 'Local subset only / ' if probes else 'Full fixture unverified / ')+w['current_probe']+' / '+probes,
             negative=neg.get(w['id'],'Full negative fixture unverified'),
             recovery=recovery.get(w['id'],'Full rollback unverified'),independent_review='ACCEPTED' if done else 'OPEN / review.md',
             hardware_qualification='Planning only' if done else 'Unqualified / '+w['hardware'],
             authorization='Local only / '+w['approval'],final_acceptance=state,implementation_sha=rev)
table('work-orders.csv',orders)
counts=[sum(r['status']==s for r in original) for s in ('Verified','Partial','Blocked')]
assert sum(counts)==len(original)
holds=sum('|HOLD|' in line for line in (here/'blockers.md').read_text('utf8').splitlines())
assert holds==11
summary=[sum(r['current_status']=='ACCEPTED' for r in closure),len(closure),*counts,
         sum(w['final_acceptance']=='ACCEPTED' for w in orders),len(orders)]
assert summary==[0,30,35,28,8,1,20]
page = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
<title>Vander / V6</title><style>
body{font:17px/1.5 system-ui;color:#123b33;background:#f6f8ef;max-width:64rem;margin:auto;padding:4vw}
header{padding:2rem;background:#07382e;color:white;border-radius:1rem}h1{line-height:1.1;color:#bef294}
summary,button,input{cursor:pointer;font:inherit;padding:.7rem}input{max-width:80%;cursor:text}
details{border-bottom:1px solid #aec3bb}p{padding-inline:.75rem}b{color:#a23708}button{float:right}
</style><header><button id=lang>العربية</button>VANDER / 06
<h1 id=heading>Trusted local development</h1><div id=counts>@EN@ · @COUNT@ gates on hold</div></header>
<p><input aria-label="Search / بحث" type=search id=q placeholder="W03 / R027"> <label><input id=openOnly type=checkbox> <span id=label>Open items only</span></label></p>
<main dir=ltr lang=en>"""
for row in orders + original:
    title = row.get("outcome", row.get("requirement"))
    detail = row.get("integration") if "outcome" in row else row["observed"]+" / "+row["missing_implementation"]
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
const ar=['تطوير محلي لأحمال موثوقة','@AR@ · @RTL@ بوابة معلّقة','البنود المفتوحة فقط','English'];
el('lang').onclick=()=>{
 const rtl=document.documentElement.lang==='en';
 document.documentElement.lang=rtl?'ar':'en'; document.documentElement.dir=rtl?'rtl':'ltr';
 ['heading','counts','label','lang'].forEach((id,i)=>el(id).textContent=(rtl?ar:en)[i])
}
</script></html>
"""
en = '{}/{} engineering closures · {} verified in scope · {} partial · {} blocked or deferred · {}/{} orders accepted'
ar = '{} من {} مكتملة هندسيًا · {} بندًا تحقق ضمن نطاقه · {} جزئيًا · {} متوقفة أو مؤجلة · قُبل {} من {}'
page=page.replace('@EN@',en.format(*summary)).replace('@AR@',ar.format(*summary).translate(str.maketrans('0123456789','٠١٢٣٤٥٦٧٨٩')))
page=page.replace('@COUNT@',str(holds)).replace('@RTL@',str(holds).translate(str.maketrans('0123456789','٠١٢٣٤٥٦٧٨٩')))
dest = here/"dashboard.html"
if "--build" in sys.argv:
    dest.write_bytes(page.encode())
assert dest.read_bytes() == page.encode()
print("71 original requirements + 10 inherited extensions, 20 unchanged fixtures, dashboard matches")
