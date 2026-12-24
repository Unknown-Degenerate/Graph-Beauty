"""Daily, opt-in repository maintenance; quotas are ceilings, not fabricated events."""
import datetime as dt
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.request import Request, urlopen

STATE = Path('/state/activity.json')

def api(path, payload=None):
    token = Path('/run/secrets/github_token').read_text().strip()
    repo = os.environ['GITHUB_REPOSITORY']
    if not re.fullmatch(r'[\w.-]+/[\w.-]+', repo):
        raise ValueError('Set GITHUB_REPOSITORY to owner/repository')
    req = Request('https://api.github.com/repos/' + repo + path,
                  data=None if payload is None else json.dumps(payload).encode(),
                  headers={'Authorization': 'Bearer '+token, 'Accept':'application/vnd.github+json', 'Content-Type':'application/json', 'X-GitHub-Api-Version':'2022-11-28'})
    with urlopen(req, timeout=30) as response:
        return json.load(response)

def save(s):
    tmp = STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(s))
    tmp.replace(STATE)

def tick(commit=False):
    if os.getenv('MAINTENANCE_ENABLED') != '1':
        return
    s = json.loads(STATE.read_text()) if STATE.exists() else {'commits':0,'issues':0,'reviews':0,'seen':[]}
    if commit:
        s['commits'] += 1
        save(s)
        return
    now = dt.datetime.now().astimezone()
    day = now.date().isoformat()
    if now.hour < int(os.getenv('MAINTENANCE_HOUR','12')) or s.get('last_day') == day:
        return
    # Mark before remote writes: avoid automatic duplicate submissions after a crash.
    s['last_day'] = day
    save(s)
    if s['issues'] < s['commits']//11:
        result = subprocess.run(['git','-c','safe.directory=/repo','diff','--check','HEAD^','HEAD','--','.',' :(exclude)output.txt'.strip()],cwd='/repo',capture_output=True,text=True)
        if result.returncode == 2 and result.stdout.strip():
            sha = subprocess.check_output(['git','-c','safe.directory=/repo','rev-parse','HEAD'],cwd='/repo',text=True).strip()
            key = 'issue:'+sha
            if key not in s['seen']:
                api('/issues',{'title':'Automated check: whitespace errors in '+sha[:12], 'body':'Automated git diff --check finding (not a human report):\n\n```\n'+result.stdout[:5000]+'\n```'})
                s['issues'] += 1; s['seen'].append(key); save(s)
    if s['reviews'] < (2*s['commits'])//11:
        for pr in api('/pulls?state=open&per_page=30'):
            key = 'review:'+str(pr['number'])+':'+pr['head']['sha']
            if key in s['seen']:
                continue
            files = api('/pulls/'+str(pr['number'])+'/files?per_page=100')
            findings = []
            for f in files:
                if f['filename']=='output.txt': continue
                if any(line.startswith('+') and not line.startswith('+++') and line.endswith((' ','\t')) for line in f.get('patch','').splitlines()):
                    findings.append(f['filename'])
            if not findings: continue
            api('/pulls/'+str(pr['number'])+'/reviews',{'commit_id':pr['head']['sha'],'event':'COMMENT','body':'Automated whitespace check: added lines contain trailing whitespace in '+', '.join(findings)+'. Please inspect these lines. This is not a comprehensive review.'})
            s['reviews'] += 1; s['seen'].append(key); save(s)
            break
    print('Maintenance counters:', s['commits'], s['reviews'], s['issues'], flush=True)
