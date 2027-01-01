"""Integer microdollars (u). Fractions are retained until aggregate settlement."""
import json
from pathlib import Path
from fractions import Fraction as F

ROOT = Path(__file__).parent
I = json.loads((ROOT / 'inputs.json').read_text())
H = 3_600_000_000

def ceil(x):
    return -(-x.numerator // x.denominator)

def usd(u):
    sign = '-' if u < 0 else ''
    a, b = divmod(abs(int(u)), 10**6)
    return f'{sign}{a}.{b:06}'

def charge(cpu_us, mib_us, stored_mib_us=0, i=I):
    if not all(type(x) is int and x >= 0 for x in (cpu_us, mib_us, stored_mib_us)):
        raise ValueError("nonnegative integer required")
    return F(cpu_us * 1024 * i['cpu_u_per_hour'] + mib_us * i['ram_u_per_gib_hour']
             + stored_mib_us * i['stored_u_per_gib_hour'], H * 1024)

def box(row, i=I):
    name, hosts, spare, v, g, fill, duty, ram_pct, factor, basis = row
    if basis not in ('physical','threads') or factor not in (0,1,2):
        raise ValueError('invalid CPU profile')
    assert 0 <= spare < hosts and min(g,v)>0 and 0 <= min(fill,duty,ram_pct) <= max(fill,duty,ram_pct) <= 100
    cpu = (i['cores'] if basis=='physical' else i['threads']) - (i['cpu_reserve'] if factor else 0)
    ram = i['gib'] - (i['ram_reserve'] if factor else 0)
    slot = g*1024 + (i['guest_overhead_mib'] if factor else 0)
    warm = i['warm_slots'] if factor else 0
    # Warm VM reserves one full shape. A burst experiment limits aggregate duty.
    slots = min((cpu-v*warm)*max(1,factor)//v, ram*1024//slot-warm)
    if slots < 0 or slots*v*duty > 100*(cpu-v*warm):
        raise ValueError('unsafe CPU assumption')
    live = slots*(hosts-spare)
    rate = F(v*duty*i['cpu_u_per_hour']+g*ram_pct*i['ram_u_per_gib_hour'],100)
    full = rate*live*i['hours']
    sales = full*fill//100
    fixed = hosts*(i['rent_usd']+sum(i['monthly_usd'].values()))*10**6
    keep = F(10000-sum(i['fee_bp'].values()),10000)
    net = int(sales*keep)-fixed
    return dict(name=name, slots=live, stranded_mib=ram*1024-slot*(slots+warm),
                intermittent=live*4, sales_u=sales, net_u=net,
                margin_bp=net*10000//sales if sales else None,
                break_even_bp=ceil(fixed*10000/(full*keep)) if full else None,
                cash90_u=3*(fixed+10**6*i['payroll_per_month_usd'])+hosts*i['setup_usd']*10**6)

def scenarios(i=I):
    return [box(row,i) for row in i['scenarios']]

def example(i=I):
    r=i['vendor']
    return {'Vander':int(charge(4*H,4096*8*H,0,i)),
            'E2B':(r['e2b_2cpu_nano_second']+r['e2b_4gib_nano_second'])*28800//1000,
            'Northflank':8*r['north_plan_u_hour'],
            'Daytona SMT':8*(r['day_core_u_hour']+4*r['day_ram_u_hour']),
            'Daytona two cores':8*(2*r['day_core_u_hour']+4*r['day_ram_u_hour']),
            'Vercel':4*r['vercel_cpu_u_hour']+32*r['vercel_ram_u_hour'],
            'Blaxel':32*3600*r['blax_gb_nano_second']//1000,
            'Sprites 4GB':4*r['sprite_cpu_u_hour']+32*r['sprite_ram_u_hour']}

def jobs(failed=10, successes=100, wake_seconds=2, stored_hours=4):
    # Full attempts, same CPU duty on wake. One wake and one 4 GiB pause per success.
    if successes <= 0 or min(failed,wake_seconds,stored_hours)<0:
        raise ValueError('invalid batch')
    wake = charge(wake_seconds*500000,wake_seconds*4096*10**6,stored_hours*4096*H)
    return int((F((successes+failed)*example()['Vander'],successes)+wake))

def report():
    lines=['# Calculated scenarios','', 'USD, rounded down to microdollars. See [assumptions](economics.md).','',
           '|Mix|Live|Sessions¹|Free MiB²|Sales/mo|Contribution/mo|Margin bp|Break-even occupancy bp|90d cash³|',
           '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for b in scenarios():
        lines.append('|'+ '|'.join(str(x if x is not None else '—') for x in
          (b['name'],b['slots'],b['intermittent'],b['stranded_mib'],usd(b['sales_u']),usd(b['net_u']),
           b['margin_bp'],b['break_even_bp'],usd(b['cash90_u'])))+'|')
    lines += ['', '¹ Perfect staggering at 25% residence. ² Per serving host after reserves and warm VM where applicable. ³ Includes payroll and setup before receipts.', '', '## Eight hours','']
    lines.extend(f'- {k} USD {usd(v)}' for k,v in example().items())
    lines += ['', '## Per success including pause and wake','']
    lines.extend(f'- {f} extra attempts per 100 successes → USD {usd(jobs(f))}' for f in (0,10,50,100))
    return '\n'.join(lines)+'\n'

if __name__ == '__main__':
    import sys
    sys.stdout.buffer.write(report().encode('utf8'))
