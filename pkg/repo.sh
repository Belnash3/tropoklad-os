#!/bin/bash
# Собрать локальную папку для публикации. Запускать от обычного пользователя.
set -euo pipefail
fail() { echo "$*" >&2; exit 1; }
[[ $# == 1 && -n $1 ]] || fail 'Укажи папку: pkg/repo.sh КУДА'
key=${TROPO_REPO_KEY:-}
[[ $key =~ ^[[:xdigit:]]{40}$ ]] || fail 'Задай TROPO_REPO_KEY: полный отпечаток ключа GPG.'
gpg --batch --list-secret-keys "$key" >/dev/null 2>&1 || fail "Нет закрытого ключа $key."
mkdir -p -- "$1"
out=$(realpath -- "$1")
cd "$(dirname "$0")"
exec 9<"$out"
flock -n 9 || fail 'В этой папке уже идёт сборка.'
work=$(mktemp -d "$out/.build.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
export PKGDEST=$work BUILDDIR=$work/build SRCDEST=$work
makepkg --nodeps --clean --nosign
shopt -s nullglob
packages=("$work"/tropoklad-[0-9]*.pkg.tar*)
(( ${#packages[@]} == 1 )) || fail 'Ожидал один собранный пакет Тропо.'
pkg=${packages[0]}
version() {
    bsdtar -xOf "$1" .PKGINFO | sed -n 's/^pkgver = //p'
}
new=$(version "$pkg")
[[ -n $new ]] || fail 'Не удалось прочитать версию пакета.'
for old in "$out"/tropoklad-*.pkg.tar*; do
    [[ $old == *.sig || ${old##*/} == tropoklad-debug-* ]] && continue
    prev=$(version "$old")
    [[ -n $prev && $(vercmp "$new" "$prev") == 1 ]] || fail "Версия $new не новее $prev."
done
gpg --local-user "$key" --detach-sign --no-armor "$pkg"
repo-add --sign --key "$key" "$work/tropoklad.db.tar.gz" "$pkg"
for db in "$work"/tropoklad.{db,files}; do
    [[ -s $db && -s $db.sig ]] || fail 'База не подписана.'
done
mv -f -- "$pkg" "$pkg.sig" "$work"/tropoklad.{db,files}* "$out/"
