// Рабочий стол при первом входе: панель сверху, обои с горами, «Находки» справа, под ними Следопыт.
const bar = new Panel;
bar.location = "top";
bar.height = 36;
bar.floating = true;
bar.opacity = "translucent";

function add(name, group, values) {
    const w = bar.addWidget(name);
    if (values) {
        w.currentConfigGroup = [group];
        for (const key in values)
            w.writeConfig(key, values[key]);
    }
}

add("org.kde.plasma.kickoff");
add("org.tropoklad.desktops");
add("org.kde.plasma.icontasks");
add("org.kde.plasma.panelspacer");
add("org.kde.plasma.digitalclock", "Appearance", { autoFontAndSize: false, fontSize: 15, fontWeight: 600, showDate: false });
add("org.kde.plasma.panelspacer");
add("org.kde.plasma.systemtray");
add("org.kde.plasma.showdesktop");

desktopsForActivity(currentActivity()).forEach(desk => {
    desk.wallpaperPlugin = "org.kde.image";
    desk.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    desk.writeConfig("Image", "file:///usr/share/wallpapers/TropokladGory/");
    desk.currentConfigGroup = ["General"];
    desk.writeConfig("arrangement", 1);      // ярлыки столбиком слева
    desk.writeConfig("sortMode", 2);         // по дате: порядок наших ярлыков задаёт first-login
});

const desk = desktops()[0];
const screen = screenGeometry(desk.screen);
const w = 416;
const px = Math.max(3, Math.min(5, Math.floor(screen.height / 270)));      // пиксель Следопыта: его рисунок 128 на 72
const petTop = screen.height - bar.height - 20 - 40 - 72 * px - 16;        // отсчёт идёт от нижнего края панели, 16 запас на сетку стола
desk.addWidget("org.tropoklad.finds", screen.width - w - 40, 76, w, Math.min(608, petTop - 16 - 76));
desk.addWidget("org.tropoklad.pet", screen.width - 128 * px - 40 - 16, petTop, 128 * px + 16, 72 * px + 16);
