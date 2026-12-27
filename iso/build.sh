#!/bin/bash
# Собрать установочный образ. Нужен Arch Linux (или контейнер archlinux) и root.
#
#   sudo iso/build.sh [куда-положить]
#
# За основу берётся официальный профиль Arch из пакета archiso, поэтому наш образ отличается от
# обычного только тем, что добавлено здесь.
set -Eeuo pipefail

repo=$(realpath "$(dirname "$0")/..")
out=$(realpath -m "${1:-$repo/out}")
work=${WORK:-/var/tmp/tropo-iso}
# shellcheck source=/dev/null
. "$repo/src/share/brand"
[[ $EUID == 0 ]] || { echo "Нужен root." >&2; exit 1; }

echo "==> Пакет $BRAND_ID"
mkdir -p "$out" "$work/pkg"
getent passwd tropo-build >/dev/null || useradd -r -M -d /nonexistent tropo-build
chown tropo-build "$work/pkg"
for dir in pkg pkg/voice; do      # второй это модель речи, 181 МБ, её makepkg скачает сам. SRC: папка, где она уже лежит
    (cd "$repo/$dir" && runuser -u tropo-build -- env HOME="$work/pkg" BUILDDIR="$work/pkg/build" \
        PKGDEST="$work/pkg" SRCDEST="${SRC:-$work/pkg}" PACKAGER="$BRAND <none>" makepkg --nodeps --force --clean)
done

echo "==> Профиль"
profile=$work/profile
[[ -e $profile ]] && { echo "Папка $work занята прошлой сборкой, убери её или задай WORK=" >&2; exit 1; }
cp -R /usr/share/archiso/configs/releng "$profile"
root=$profile/airootfs
cp -RT "$repo/iso/airootfs" "$root"
cat "$repo/iso/packages" >> "$profile/packages.x86_64"
cp "$repo/iso/splash.png" "$profile/syslinux/splash.png"
grep -rl 'Arch Linux' "$profile"/{grub,efiboot,syslinux} --include='*.cfg' --include='*.conf' |
    xargs sed -i -e "s/Arch Linux install medium/$BRAND_LATIN/" -e "s/^MENU TITLE Arch Linux/MENU TITLE $BRAND_LATIN/"

share=$root/usr/share/tropo-install
install -Dm755 "$repo/install/tropo-install" "$root/usr/local/bin/tropo-install"
install -Dm644 -t "$share" "$repo"/install/{desktop.packages,kxkbrc,live.py} "$repo"/src/share/{brand,models.toml} "$repo/src/tropo/fetch.py"
# В шрифте консоли нет половинок блока, поэтому там буквы из целых.
sed 's/▀/█/g; s/▄/█/g' "$repo/src/share/banner.txt" > "$share/banner.txt"
install -Dm644 -t "$share/repo" "$work"/pkg/*.pkg.tar.*
repo-add -q "$share/repo/$BRAND_ID.db.tar.gz" "$share"/repo/*.pkg.tar.*
{
    cat "$profile/pacman.conf"
    printf '\n[%s]\nSigLevel = Optional TrustAll\nServer = file:///usr/share/tropo-install/repo\n' "$BRAND_ID"
} > "$share/pacman.conf"

cat >> "$profile/profiledef.sh" <<END

# ---------- $BRAND_LATIN ----------
iso_name="$BRAND_ID"
iso_version="$(sed -n 's/^pkgver=//p' "$repo/pkg/PKGBUILD")"
iso_label="TROPO_\$(date --date="@\${SOURCE_DATE_EPOCH:-\$(date +%s)}" +%Y%m)"
iso_publisher="$BRAND_LATIN"
iso_application="$BRAND_LATIN installer, based on Arch Linux"
airootfs_image_tool_options=('-comp' 'zstd' '-Xcompression-level' '15' '-b' '1M')
file_permissions+=(["/usr/local/bin/tropo-install"]="0:0:755")
END

{ printf '\n\e[1;32m'; cat "$share/banner.txt"; printf '\e[0m'; cat "$repo/iso/motd"; } > "$root/etc/motd"

echo "==> Образ"
mkarchiso -v -w "$work/iso" -o "$out" "$profile"
cp "$work"/pkg/"$BRAND_ID"-[0-9]*.pkg.tar.zst "$out/"      # тот же пакет отдельно: им обновляют уже стоящую систему
cd "$out"
for f in "$BRAND_ID"-*.{iso,pkg.tar.zst}; do sha256sum "$f" > "$f.sha256"; done
if [[ -n ${TROPO_SIGNING_KEY:-} ]]; then
    [[ -f $TROPO_SIGNING_KEY ]] || { echo "Нет закрытого ключа подписи: $TROPO_SIGNING_KEY" >&2; exit 1; }
    for f in "$BRAND_ID"-*.iso; do
        ssh-keygen -Y sign -f "$TROPO_SIGNING_KEY" -n file "$f.sha256"
    done
    echo "Образы подписаны ключом из TROPO_SIGNING_KEY."
else
    echo "ВНИМАНИЕ: TROPO_SIGNING_KEY не задан, образы не подписаны." >&2
fi
ls -lh "$out"
