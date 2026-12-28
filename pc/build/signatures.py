from pathlib import Path
import base64,tarfile
count=0
for db in Path('db').glob('*.db'):
 with tarfile.open(db,'r:*') as archive:
  for f in archive:
   if not f.name.endswith('/desc'):continue
   raw=archive.extractfile(f).read().decode()
   name=raw.split('%FILENAME%\n',1)[1].splitlines()[0]
   if not (Path('cache')/name).is_file() or '/' in name:continue
   key=raw.split('%PGPSIG%\n',1)[1].splitlines()[0]
   (Path('cache')/(name+'.sig')).write_bytes(base64.b64decode(key,validate=True))
   count+=1
print(count,'Arch package signatures')

