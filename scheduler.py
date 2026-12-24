import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import subprocess
import time
from github_activity import tick

PATTERN = (1,2,1,0,0,1,4,3,0,0,5,1,2,4,0,3,1,2,5,0,2)
STATE = Path('/state/schedule.json')
HOUR = int(os.getenv('COMMIT_HOUR', '22'))

def git(*args):
    return subprocess.check_output(['git', '-c', 'safe.directory=/repo', *args], cwd='/repo', text=True).strip()

def save(state):
    tmp = STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE)

def main():
    STATE.parent.mkdir(parents=True, exist_ok=True)
    lock = open('/state/lock', 'w')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    git('rev-parse', '--is-inside-work-tree')
    if git('branch', '--show-current') != 'bot-automation':
        raise RuntimeError('Refusing to run outside bot-automation')

    os.environ['GIT_COMMITTER_NAME'] = os.environ['GIT_AUTHOR_NAME']
    os.environ['GIT_COMMITTER_EMAIL'] = os.environ['GIT_AUTHOR_EMAIL']
    state = json.loads(STATE.read_text()) if STATE.exists() else {'index': 0, 'next': dt.date.today().isoformat()}
    save(state)
    while True:
        try:
            now = dt.datetime.now().astimezone()
            if state.get('pending_push'):
                git('push', 'origin', 'HEAD:refs/heads/bot-automation')
                state.pop('pending_push')
                save(state)
            if now.date() >= dt.date.fromisoformat(state['next']) and now.hour >= HOUR:
                day = now.date().isoformat()
                marker = f'Automated heartbeat: {day}'
                # Recover a commit completed before state was saved.
                if marker not in git('log', '-1', '--format=%s'):
                    if git('status', '--porcelain', '--', 'output.txt'):
                        raise RuntimeError('Repository is dirty; commit or stash changes first')
                    with open('/repo/output.txt', 'a') as f:
                        f.write(f'Commit: {now.isoformat().replace("T", " T ", 1)}\n')
                    git('commit', '--only', '-m', marker, '--', 'output.txt')
                i = state['index']
                state = {'index': (i+1)%len(PATTERN), 'next': (now.date()+dt.timedelta(days=PATTERN[i]+1)).isoformat(), 'pending_push': os.getenv('PUSH') == '1'}
                save(state)
                print('Next execution:', state['next'], flush=True)
                tick(commit=True)
        except Exception as exc:
            print('Error:', exc, flush=True)
        try:
            tick()
        except Exception as exc:
            print('Maintenance error:', exc, flush=True)
        time.sleep(60)

if __name__ == '__main__':
    main()
