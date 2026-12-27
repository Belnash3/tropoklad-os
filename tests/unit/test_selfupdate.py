import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import suppress
from pathlib import Path
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[2]


@unittest.skipUnless(shutil.which("pacman"), "нужен pacman")
class Repository(unittest.TestCase):
    def test_updates(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            env = dict(os.environ, LC_ALL="C.UTF-8", GNUPGHOME=folder, HOME=folder, TMPDIR=folder,
                       TROPO_ETC=str(home / "etc"), TROPO_STATE=str(home / "state"), TROPO_SHARE=folder)
            own = [] if os.getuid() == 0 else ["unshare", "-r"]
            subprocess.run([*own, sys.executable, str(Path(__file__).resolve())], cwd=folder,
                           env=env, check=True, timeout=120)


def run(*cmd):
    return subprocess.check_output(cmd, text=True).strip()


def package(version, extra="", needs=""):
    tree = Path("package")
    modules = tree / "usr/lib/tropo/app/tropo"
    shutil.copytree(PROJECT / "src/tropo", modules, ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
    (modules / "extra.py").write_text(extra)
    (tree / "usr/bin").mkdir(exist_ok=True)
    shutil.copy(PROJECT / "src/tropo.launcher", tree / "usr/bin/tropo")
    (tree / "usr/bin/tropo").chmod(0o755)
    (tree / ".PKGINFO").write_text(f"pkgname = tropoklad\npkgver = {version}-1\narch = any\npkgdesc = test\nsize = 100\n"
                                    + (f"depend = {needs}\n" if needs else ""))
    pkg = Path(f"tropoklad-{version}-1-any.pkg.tar.gz").absolute()
    run("bsdtar", "-czf", pkg, "-C", tree, ".PKGINFO", "usr")
    return pkg


def sign(path, key):
    run("gpg", "--batch", "--yes", "--local-user", key, "--detach-sign", path)


def publish(pkg, signer):
    sign(pkg, signer)
    run("repo-add", "--sign", "--key", signer, "tropoklad.db.tar.gz", pkg)


def check_publisher(key):
    # Подставляем только сборку архива. Подписи, сравнение и публикация настоящие.
    builder = Path("makepkg")
    builder.write_text('#!/bin/bash\ncp "$ARCHIVE" "$PKGDEST/"\n')
    builder.chmod(0o700)
    dest = Path("public").absolute()
    cmd = [PROJECT / "pkg/repo.sh", dest]
    env = dict(os.environ, PATH=f"{Path.cwd()}:{os.environ['PATH']}", TROPO_REPO_KEY="")
    assert subprocess.run(cmd, env=env, capture_output=True).returncode
    env["TROPO_REPO_KEY"] = key
    for v in (1, 2, 2, 1):
        env["ARCHIVE"] = str(package(v))
        exists = (dest / Path(env["ARCHIVE"]).name).is_file()
        result = subprocess.run(cmd, env=env, capture_output=True)
        assert bool(result.returncode) == exists, result.stderr
    for name in ("tropoklad.db", "tropoklad-1-1-any.pkg.tar.gz", "tropoklad-2-1-any.pkg.tar.gz"):
        run("gpg", "--verify", dest / (name + ".sig"), dest / name)


def check_interface():
    from tropo import cli, daily, engine, selfupdate
    with (patch.object(cli.games, "prepare", return_value=(unittest.mock.Mock(since=0, describe=lambda: "Arch"), [], [])),
          patch.object(cli.upgrade, "news", return_value=""),
          patch.object(cli, "yes", return_value=True) as yes,
          patch.object(engine, "apply", return_value=engine.Outcome(5, True, "ok")) as change,
          patch("builtins.print") as output):
        cli.cmd_update(None)
        yes.assert_called_once()
        assert [c.args[0] for c in change.call_args_list] == [[("update_system", {})], [("update_self", {})]]
        change.reset_mock()
        with (patch.object(daily, "diagnose", return_value=[]), patch.object(daily, "updates", return_value=0),
              patch.object(daily, "load_config", return_value={"agent": {"mode": "auto", "improve": False}}),
              patch.object(daily.pantry, "daily_check"), patch.object(daily.pantry, "warning", return_value="")):
            report = daily.run(None)
            assert any("3-1" in line and "tropo update" in line for line in report["lines"])
            change.assert_not_called()
        with patch.object(selfupdate, "source", return_value="file:///absent"):
            cli.cmd_update(None)
            change.assert_called_once()
            assert change.call_args.args[0] == [("update_system", {})]
            output.assert_called_with(selfupdate.OFFLINE)


def exercise():
    sys.path.insert(0, str(PROJECT / "src"))
    from tropo import actions, engine, journal, selfupdate
    root = Path.cwd() / "root"
    selfupdate.ROOT = root
    (root / "var/lib/pacman").mkdir(parents=True)
    (root / "var/log").mkdir()
    (root / "var/cache/pacman/pkg").mkdir(parents=True)
    Path("arch").mkdir()
    Path("initial.conf").write_text(f"[options]\nSigLevel = Never\n[extra]\nServer = {(Path.cwd() / 'arch').as_uri()}\n")
    Path("helper").mkdir()
    Path("helper/.PKGINFO").write_text("pkgname = helper\npkgver = 1-1\narch = any\npkgdesc = test\nsize = 1\n")
    run("bsdtar", "-czf", "arch/helper-1-1-any.pkg.tar.gz", "-C", "helper", ".PKGINFO")
    run("repo-add", "arch/extra.db.tar.gz", "arch/helper-1-1-any.pkg.tar.gz")
    pac = ("pacman", "--config", str(Path("initial.conf").absolute()), "--root", root)
    selfupdate.ARCH = tuple(map(str, pac))
    run(*pac, "-Sy")
    run(*pac, "-U", "--noconfirm", package(2))
    # Установщик ставит Тропо с образа и оставляет в системе неподписанную базу с тем же именем.
    run("repo-add", "stale.db.tar.gz", package(1))
    shutil.copy("stale.db.tar.gz", root / "var/lib/pacman/sync/tropoklad.db")
    for uid in ("work", "reserve", "other"):
        run("gpg", "--batch", "--passphrase", "", "--quick-gen-key", uid, "ed25519", "sign", "0")
    work, reserve, other = [s.split(":")[9] for s in run("gpg", "--with-colons", "--list-keys").splitlines()
                            if s.startswith("fpr:")]
    ring = selfupdate.keyfile(".gpg")
    ring.parent.mkdir(parents=True)
    run("gpg", "--output", ring, "--export", work, reserve)
    selfupdate.keyfile("-trusted").write_text(f"{work}:4:\n{reserve}:4:\n")
    selfupdate.keyfile("-revoked").touch()
    brand = Path("brand")
    brand.write_text(f'BRAND_REPO="{Path.cwd().as_uri()}"\n')
    with patch.object(selfupdate, "sh", side_effect=AssertionError):
        brand.write_text('BRAND_REPO="http://example.org"')
        assert selfupdate.update().out == ""
        brand.write_text('BRAND_REPO=""')
        assert selfupdate.update().out == ""
        brand.write_text(f'BRAND_REPO="{Path.cwd().as_uri()}"')
        ring.rename("away")
        assert selfupdate.update().out == ""
        Path("away").rename(ring)
    assert not actions.ALL["update_self"].auto
    engine.SETTLE = 0
    engine.health.probe = lambda: None
    engine.health.worse = lambda *_: []
    engine.sh = lambda *_: None
    engine.look.restore = lambda _: None
    engine.snap.post = lambda *_: 2

    def save(_):
        shutil.copytree(root, "before", dirs_exist_ok=True)
        return 1

    def restore(*_):
        shutil.rmtree(root)
        Path("before").rename(root)

    engine.snap.pre = save
    engine.snap.revert = restore

    def apply(success=False):
        done = engine.apply([("update_self", {})], "test", "", "test")
        assert done.ok == success, done.text
        assert journal.get(done.id)["status"] == ("done" if success else "reverted")
        assert run(*pac, "-Q", "tropoklad") == ("tropoklad 3-1" if success else "tropoklad 2-1")
        return done.text

    check_publisher(work)
    publish(package(1), work)
    assert "старую" in apply()
    pkg = package(3)
    publish(pkg, work)
    assert selfupdate.update().out == "3-1"
    check_interface()
    Path("tropoklad.db.sig").unlink()
    apply()
    publish(pkg, other)
    assert "не нашим ключом" in apply()
    publish(pkg, work)
    selfupdate.keyfile("-revoked").write_text(work + "\n")
    apply()
    selfupdate.keyfile("-revoked").write_text("")
    sign(pkg, other)
    apply()
    sign(pkg, work)
    pkg.write_bytes(b"broken")
    apply()
    publish(package(3, "raise RuntimeError"), work)
    assert "перед установкой" in apply()
    publish(package(3), work)
    Path("etc").mkdir()
    Path("etc/agent.toml").write_text("[agent]\nmode = 'bad'")
    assert "перед установкой" in apply()
    Path("etc/agent.toml").write_text("[agent]\nmode = 'ask'")
    publish(package(3, f'if __file__.startswith("{root}/"): raise RuntimeError'), work)
    assert "установить и запустить" in apply()
    publish(package(3, needs="nowhere"), work)
    assert "нужны новой версии" in apply()
    publish(package(3, needs="helper"), reserve)
    real = selfupdate.sh

    def interrupt(*args, **kwargs):
        result = real(*args, **kwargs)
        if "-U" in args:
            assert result.ok, result.out
            raise KeyboardInterrupt
        return result

    with patch.object(selfupdate, "sh", interrupt):
        assert "прервано" in apply()
    def crash(*args, **kwargs):
        if "-U" in args:
            # Пакет успел заменить часть файлов, процесс исчез до записи результата.
            (root / "usr/lib/tropo/app/tropo/extra.py").write_text("broken")
            raise SystemExit
        return real(*args, **kwargs)

    with patch.object(selfupdate, "sh", crash), suppress(SystemExit):
        apply()
    assert journal.get()["status"] == "started"
    assert engine.recover_self()
    assert not (root / "usr/lib/tropo/app/tropo/extra.py").read_text()
    assert not engine.recover_self()
    assert subprocess.run([*pac, "-Q", "helper"], capture_output=True).returncode      # вернулось и это
    apply(True)
    assert "Installed as a dependency" in run(*pac, "-Qi", "helper")
    assert selfupdate.update().out == ""
    brand.write_text('BRAND_REPO="file:///absent"\n')
    assert selfupdate.update().out == selfupdate.OFFLINE


if __name__ == "__main__":
    try:
        exercise()
    finally:
        run("gpgconf", "--kill", "gpg-agent")
