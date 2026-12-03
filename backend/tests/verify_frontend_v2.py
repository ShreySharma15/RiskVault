"""Capture actual frontend command exits/logs for the V2 verification receipt."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    env=os.environ.copy()
    env['RISKVAULT_NEXT_DIST_DIR']='.next-v2-test'
    env['NEXT_PUBLIC_API_URL']='http://localhost:8100'
    commands={'typecheck':[shutil.which('node'),'node_modules/typescript/bin/tsc','--noEmit'],
              'production_build':[shutil.which('node'),'node_modules/next/dist/bin/next','build']}
    checks={}
    for name,command in commands.items():
        result=subprocess.run(command,cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
        log=ROOT/f'reports/v2-frontend-{name}.log'
        log.write_text(result.stdout,encoding='utf-8')
        checks[name]={'command':command,'exit_code':result.returncode,'log':str(log.relative_to(ROOT))}
        (ROOT/'reports/v2-frontend-checks.json').write_text(json.dumps(checks,indent=2),encoding='utf-8')
        print(name,'exit',result.returncode,flush=True)
        if result.returncode:
            print(result.stdout[-4000:]);raise SystemExit(result.returncode)
