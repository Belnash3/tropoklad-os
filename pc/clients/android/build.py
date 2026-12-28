"""Build the Android client without Gradle. External signing material stays outside the source tree."""
from pathlib import Path
import os,subprocess as sp,sys,tempfile,shutil,zipfile,secrets
here=Path(__file__).resolve().parent
def run(*cmd):
    sp.run(list(map(str,cmd)),check=True)
def assemble(sdk,assets,target):
    tools=sdk/"build-tools"/os.environ.get("TROPO_ANDROID_BUILD_TOOLS","36.0.0")
    jar=sdk/"platforms/android-34/android.jar"
    assert jar.is_file() and (assets/"core/rfb.js").is_file()
    def exe(name):
        suffix="" if os.name!="nt" else ".bat" if name in ("d8","apksigner") else ".exe"
        return tools/(name+suffix)
    target=target.resolve()
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix="android-") as tmp:
        tmp=Path(tmp);classes=tmp/"classes";dex=tmp/"dex"
        classes.mkdir();dex.mkdir();web=tmp/"assets/web"
        shutil.copytree(assets,web)
        shutil.copytree(here.parents[1]/"remote/web",web,dirs_exist_ok=True)
        for f in (assets.parent/"legal").glob("*"):shutil.copyfile(f,web/f.name)
        run(exe("aapt2"),"compile","--dir",here/"res","-o",tmp/"compiled.zip")
        run(exe("aapt2"),"link","-I",jar,"--manifest",here/"AndroidManifest.xml","-A",web.parent,"-o",tmp/"skeleton.apk",tmp/"compiled.zip")
        run("javac","--release","8","-encoding","UTF-8","-classpath",jar,"-d",classes,*list((here/"java").rglob("*.java")))
        run("jar","cf",tmp/"compiled.jar","-C",classes,".")
        run(exe("d8"),"--release","--min-api","26","--lib",jar,"--output",dex,tmp/"compiled.jar")
        with zipfile.ZipFile(tmp/"skeleton.apk","a") as z:
            for d in dex.glob("*.dex"):z.write(d,d.name)
        run(exe("zipalign"),"-f","-p","4",tmp/"skeleton.apk",tmp/"unsigned.apk")
        if "TROPO_KEYSTORE" in os.environ:
            key=Path(os.environ["TROPO_KEYSTORE"])
            assert key.exists() and os.environ.get("TROPO_STOREPASS")
        else:
            # Local development builds have a one-time identity by design.
            key=tmp/"test-signing.p12"
            os.environ["TROPO_STOREPASS"]=secrets.token_urlsafe(27)
            run("keytool","-genkeypair","-alias","link","-validity","3650","-keyalg","RSA","-keysize","3072",
                "-keystore",key,"-storepass:env","TROPO_STOREPASS","-dname","CN=Tropo Link local build")
        run(exe("apksigner"),"sign","--ks",key,"--ks-pass","env:TROPO_STOREPASS","--v4-signing-enabled","false","--out",target,tmp/"unsigned.apk")
        run(exe("apksigner"),"verify","--verbose",target)
        run(exe("zipalign"),"-c","-p","4",target)
if __name__=="__main__":assemble(*(Path(p).resolve() for p in sys.argv[1:]))

