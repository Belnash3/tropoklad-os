"""Fetch only official Electron release assets. Digests pinned from the release manifest."""
from pathlib import Path
import concurrent.futures,hashlib,sys,subprocess
VERSION="45.8.2"
HASHES={"win32":"995589212d0daceb6e37e828dcc565765c343aba9bf2b7acbc4f912c8b1be3b3",
        "linux":"fac4e412c83c71d4fe78c098aba46486db84e76e7511bce28dfe914ee2c737a3"}
def fetch(platform):
    archive=Path(f"electron-v{VERSION}-{platform}-x64.zip")
    def verified():
        if not archive.is_file():return False
        with archive.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()==HASHES[platform]
    if not verified():
        subprocess.run(["curl","-fLsS","--retry","3","--connect-timeout","12","--max-time","360",
                        "https://github.com/electron/electron/releases/download/v"+VERSION+"/"+archive.name,
                        "-o",str(archive)],check=True)
    if not verified():raise RuntimeError("Bad digest: "+archive.name)
    print("OK",archive,archive.stat().st_size,flush=True)
    return archive
if __name__=="__main__":
    with concurrent.futures.ThreadPoolExecutor(2) as pool:list(pool.map(fetch,sys.argv[1:] or HASHES))

