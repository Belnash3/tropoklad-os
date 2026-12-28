#!/usr/bin/python3
from pathlib import Path
import concurrent.futures, hashlib, subprocess, sys
from urllib.parse import unquote
def get(r):
 name,url,sha,size=r.split()
 f=Path('cache')/unquote(url.split('/')[-1]); temp=f.with_suffix(f.suffix+'.tmp')
 def valid(p):
  if not p.exists() or p.stat().st_size!=int(size): return False
  with p.open('rb') as fd: return hashlib.file_digest(fd,'sha256').hexdigest()==sha
 if valid(f):return True
 if not f.resolve().is_relative_to(Path("cache").resolve()) or not name or "/" in name:
  raise ValueError("Invalid filename")
 urls=[url.replace('geo.mirror.pkgbuild.com',server) for server in
       ['geo.mirror.pkgbuild.com','fastly.mirror.pkgbuild.com','mirror.rackspace.com/archlinux']]
 urls.append("https://archive.archlinux.org/packages/"+name[0]+"/"+name+"/"+url.split('/')[-1])
 for candidate in urls:
  result=subprocess.run(['curl','-fsSL','--proto','=https','--connect-timeout','8','--max-time','150','--retry','1','-o',str(temp),candidate],capture_output=True)
  if not result.returncode and valid(temp):
   temp.replace(f)
   return True
 print('MISSING',name,url,flush=True)
 return False
with concurrent.futures.ThreadPoolExecutor(7) as ex:
 items=[a for f in (sys.argv[1:] or ['tmp/plan']) for a in Path(f).read_text().splitlines() if a.startswith(tuple('abcdefghijklmnopqrstuvwxyz0123456789')) and 'https://' in a]
 results=list(ex.map(get,items))
 print('Validated',sum(results),'of',len(results))
 sys.exit(int(not all(results)))

