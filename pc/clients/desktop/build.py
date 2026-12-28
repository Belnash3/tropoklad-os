from pathlib import Path
import shutil,stat,sys,zipfile,os
from runtime import fetch,HASHES
HERE=Path(__file__).resolve().parent
def bundle(out,platform):
    archive=fetch(platform)
    dest=Path(out)/("Tropo-Link-0.5.0-"+("Windows" if platform=="win32" else "Linux")+"-x64.zip")
    dest.parent.mkdir(parents=True,exist_ok=True)
    name="TropoLink"+(".exe" if platform=="win32" else "")
    prefix="Tropo-Link/"
    with zipfile.ZipFile(archive) as src,zipfile.ZipFile(dest,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        def add(filename,data,perm=0o644):
            entry=zipfile.ZipInfo(prefix+filename,(2026,12,28,0,0,0))
            entry.create_system=3
            entry.external_attr=(stat.S_IFREG|perm)<<16
            z.writestr(entry,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=5)
        for ent in src.infolist():
            safe=ent.filename
            assert not safe.startswith("/") and ".." not in Path(safe).parts
            if ent.is_dir() or safe=="resources/default_app.asar":continue
            if safe in ("electron","electron.exe"):safe=name
            executable=safe==name or (ent.external_attr>>16)&0o111
            add(safe,src.read(ent),0o755 if executable else 0o644)
        for path in [*HERE.glob("*.cjs"),HERE/"home.html",HERE/"home.js",HERE/"package.json",HERE/"desktop.css",
                     HERE.parents[1]/"remote/web/link.css",HERE.parents[1]/"remote/web/mark.svg"]:
            add("resources/app/"+path.name,path.read_bytes())
        add("README.txt",("Tropo Link 0.5.0\n\nРаспакуйте архив целиком. Запустите "+name+".\n"+
            "На Linux при необходимости дайте файлу право запуска командой chmod +x TropoLink.\n"+
            "Введите адрес сервера и сверьте SHA-256 по доверенному каналу. Сеанс открывается по HTTPS.\n"+
            "Ctrl + Alt + Shift + Q освобождает клавиши и выводит из полного экрана.\n"+
            "Передача голоса отключается при выходе. Не вводите пароль на чужом сервере.\n"+
            "Клиент хранит адрес и отпечаток сервера в профиле. Пароль не сохраняется.\n"+
            "Встроенная среда Electron распространяется по лицензиям LICENSE и LICENSES.chromium.html.\n").encode())
    with zipfile.ZipFile(dest) as z:
        assert not z.testzip() and prefix+"resources/app/main.cjs" in z.namelist()
    print("Validated",dest,dest.stat().st_size)
if __name__=="__main__":
    for platform in (sys.argv[2:] or HASHES):bundle(sys.argv[1],platform)

