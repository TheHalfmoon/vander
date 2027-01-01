"""Owner-only catalog. Immutable parent names and ceiling configuration."""
import re
from .store import need

def create(service,db,method,path,data):
    need(method=='POST',405,'METHOD')
    kind=path.split('/')[-1]
    names={'organizations':{'org'},'projects':{'org','project'},'tasks':{'org','project','task','agent'}}[kind]
    need(set(data)==names|{'cap_u'} and type(data['cap_u']) is int and service.hold<=data['cap_u']<=10**12)
    for name in names:
        need(type(data[name]) is str and re.fullmatch('[a-z0-9-]{1,48}',data[name]))
    cap=data['cap_u']
    org=data['org']
    project=data.get('project')
    def budget(key):
        need(not service.budget(db,key),409,'CONFLICT')
        db.execute('INSERT INTO budgets(id,cap) VALUES(?,?)',(key,cap))
    if kind=='organizations':
        budget('org/'+org)
        budget('wallet/'+org)
        key=org
    else:
        parent=service.budget(db,'org/'+org)
        need(parent,404,'ORG')
        need(cap<=parent['cap'],422,'BUDGET')
        if kind=='projects':
            budget('project/'+project)
            service.audit(db,'owner','project-parent',org+'/'+project)
            key=project
        else:
            parent=service.budget(db,'project/'+project)
            need(parent and (db.execute("SELECT 1 FROM audit WHERE actor='owner' AND action='project-parent' AND resource=?",
                (org+'/'+project,)).fetchone() or db.execute('SELECT 1 FROM tasks WHERE org=? AND project=?',(org,project)).fetchone()),404,'PROJECT')
            need(cap<=parent['cap'],422,'BUDGET')
            key=data['task']
            agent=data['agent']
            need(not db.execute('SELECT 1 FROM tasks WHERE id=? OR (agent=? AND (project<>? OR org<>?))',
                                (key,agent,project,org)).fetchone(),409,'CONFLICT')
            service.seed(db,key,project,agent,org,cap)
    service.audit(db,'owner','catalog-'+kind,key)
    return 200,dict(id=key,cap_u=cap)
