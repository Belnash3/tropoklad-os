#!/usr/bin/python3 -I
"""Тропоклад — пользовательские поверхности Wayland, диспетчер приложений и диалог."""
import calendar, datetime, json, os, re, socket, struct, subprocess as sp, sys, threading, time, tomllib
from pathlib import Path
import gi
gi.require_version("Gtk","3.0")
gi.require_version("Gdk","3.0")
gi.require_version("GioUnix","2.0")
from gi.repository import GioUnix
gi.require_version("GtkLayerShell","0.1")
from gi.repository import Gtk, Gdk, Gio, GLib, GdkPixbuf, Pango, GtkLayerShell as Layer
sys.path[:0] = ["/usr/lib/tropoklad", "/usr/lib/tropo/app"]
import voice_input as voice
HOME = Path.home()
CFG = HOME/".config/tropoklad"
RUN = Path(os.environ["XDG_RUNTIME_DIR"])
EDITION = Path("/etc/tropoklad/edition").read_text().strip()
LIVE = Path("/run/archiso").exists()
THEMES = Path("/usr/share/tropoklad/themes")
CSS = Path("/usr/lib/tropoklad/style.css").read_text()
ASSET = Path("/usr/share/plasma/plasmoids/org.tropoklad.pet/contents/ui")
E = Layer.Edge
def box(vertical=False, spacing=8, name=""):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,spacing=spacing)
    if name: b.set_name(name)
    return b
def add(parent, child, fill=False, end=False):
    (parent.pack_end if end else parent.pack_start)(child, fill, fill, 0)
    return child
def label(text="", name="", align=0, wrap=0):
    l = Gtk.Label(label=text, xalign=align)
    if name: l.set_name(name)
    if wrap:
        l.set_line_wrap(True)
        l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        l.set_max_width_chars(wrap)
    return l
def button(text, cb, name="", tip=""):
    b = Gtk.Button.new_with_label(text)
    if name: b.set_name(name)
    if tip: b.set_tooltip_text(tip)
    b.connect("clicked",lambda *_: cb())
    return b
def tile(head,sub,cb,icon=""):
    b = button("",cb,"tile")
    b.remove(b.get_child())
    row=box(False,11)
    if icon: add(row,label(icon,"large"))
    col=add(row,box(True,3),True)
    add(col,label(head,"headline"))
    if sub: add(col,label(sub,"sub"))
    b.add(row)
    return b
def cliplabel(l, chars=30):
    l.set_ellipsize(Pango.EllipsizeMode.END)
    l.set_max_width_chars(chars)
    return l
def viewport(child,height):
    s=Gtk.ScrolledWindow()
    s.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
    s.set_min_content_height(height)
    s.set_max_content_height(height)
    s.add(child)
    return s
def launch(*args):
    try:
        sp.Popen(args,stdin=sp.DEVNULL,start_new_session=True)
    except OSError as e:
        print("launch",args[0],e,flush=True)
def query(*args):
    try:
        return sp.check_output(args,timeout=2,stderr=sp.DEVNULL,text=True).strip()
    except (OSError,sp.SubprocessError):
        return ""
def work(fn,*a):
    threading.Thread(target=fn,args=a,daemon=True).start()
def dispatch(fn,*a):
    def call():
        fn(*a)
        return False
    GLib.idle_add(call)
def surface(level, anchors, gap=0, exclusive=False, keyboard=False, ns="shell"):
    w = Gtk.Window()
    w.set_decorated(False)
    Layer.init_for_window(w)
    Layer.set_namespace(w,"tropoklad-"+ns)
    if ns in ("files","assistant","finds","bar"):
        Layer.set_monitor(w,Gdk.Display.get_default().get_monitor(0))
    Layer.set_layer(w,level)
    for edge in anchors:
        Layer.set_anchor(w,edge,True)
        Layer.set_margin(w,edge,gap)
    if exclusive: Layer.auto_exclusive_zone_enable(w)
    if keyboard: Layer.set_keyboard_mode(w,Layer.KeyboardMode.EXCLUSIVE)
    else: Layer.set_keyboard_mode(w,Layer.KeyboardMode.NONE)
    return w
def read_ip():
    return "  ·  ".join(re.findall(r"inet ([0-9.]+)/", query("ip","-4","-o","addr","show","scope","global"))) or "Нет сети"
def name_theme(t):
    return "Тропоклад" if t=="tropoklad" else t.replace("-"," ").title()
class Desk:
    def __init__(self):
        CFG.mkdir(exist_ok=True,parents=True)
        self.provider=Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),self.provider,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.palette()
        self.popup=self.toast=self.field=self.micbutton=None
        self.page=self.recording=self.status=""
        self.generation=0
        self.record=self.asking=self.pending=False
        self.history=[]
        self.draft=""
        self.timer=0
        self.previous=(0,0)
        self.cur_ws=1
        self.apps=[]
        self.busy=False
        self.voice=voice.Dictation(dispatch,self.setvoice,self.said)
        Gtk.Settings.get_default().set_property("gtk-icon-theme-name","Tropoklad")
        self.resizing=0
        self.layout()
        screen=Gdk.Screen.get_default()
        screen.connect("monitors-changed",self.resize)
        screen.connect("size-changed",self.resize)
        self.ipc()
        self.update()
        GLib.timeout_add(1000,self.update)
        GLib.timeout_add(140,self.animate)
        work(self.watch)
    def layout(self):
        self.output=Gdk.Display.get_default().get_monitor(0)
        self.pose=None
        self.area=Gdk.Display.get_default().get_monitor(0).get_geometry()
        self.narrow=self.area.width<1040
        self.pixel=3.75 if self.area.height>=800 else 3.25 if self.area.height>=690 else 3
        self.petw,self.peth=round(128*self.pixel),round(72*self.pixel)
        self.findheight=max(220,min(356, self.area.height-self.peth-160))
        self.findtop=min(round(self.area.height*.27),self.area.height-self.peth-self.findheight-94)
        self.showfinds=self.area.width>=940 and self.area.height>=645 and not (CFG/"finds.hidden").exists()
        self.bar()
        self.shortcuts()
        self.companion()
    def resize(self,*_):
        if self.resizing:GLib.source_remove(self.resizing)
        self.resizing=GLib.timeout_add(250,self.rebuild)
    def rebuild(self):
        self.resizing=0
        display=Gdk.Display.get_default()
        if not display.get_n_monitors():return False
        page=self.page
        typed=self.letter.get_text()
        field=self.field.get_text() if isinstance(self.field,Gtk.Entry) else None
        self.close()
        self.monitor.cancel()
        if self.recalc:GLib.source_remove(self.recalc)
        for widget in [self.desktop,self.panel,self.pet]+([self.finds] if self.showfinds else []):
            widget.destroy()
        self.layout()
        self.letter.set_text(typed)
        self.update()
        work(self.read_sway)
        if page:
            self.show(page,True)
            if field is not None and isinstance(self.field,Gtk.Entry):self.field.set_text(field)
        return False
    def palette(self):
        if sp.call(["/usr/bin/tropo-theme"])!=0:
            (CFG/"theme").write_text("tropoklad")
            sp.check_call(["/usr/bin/tropo-theme"])
        colors=tomllib.loads((CFG/"colors.toml").read_text())
        self.theme=(CFG/"theme").read_text()
        fg=colors["foreground"]
        bg=colors["background"]
        act=colors["accent"]
        def luma(x):
            r,g,b=bytes.fromhex(x[1:])
            return .2126*r+.7152*g+.0722*b
        colorset=dict(fg=fg,bg=bg,mint=act,sel=colors["selection"],sub=f"mix({fg},{bg},0.28)",
                       layer=f"mix({bg},{fg},0.055)",floor=colors.get("dark_background",bg),
                       edge=f"mix({bg},{act},0.30)",ink="#051b13" if luma(act)>136 else "#ffffff")
        for value in (fg,bg,act,colorset["sel"],colorset["floor"]):
            if not re.fullmatch("#[0-9a-fA-F]{6}",value): raise ValueError("Invalid palette")
        defines="".join(f"@define-color {key} {value};\n" for key,value in colorset.items())
        self.provider.load_from_data((defines+CSS).encode())
    def bar(self):
        self.panel=surface(Layer.Layer.TOP,[E.TOP,E.LEFT,E.RIGHT],exclusive=True,ns="bar")
        overlay=Gtk.Overlay()
        self.panel.add(overlay)
        top=box(False,4,"top")
        overlay.add(top)
        add(top,button("󰛡",lambda:self.show("menu"),"brand","Тропоклад  ·  Win + Пробел"))
        self.ws=[]
        for i in range(1,11):
            self.ws.append(add(top,button(str(i%10),lambda n=i: launch("swaymsg","-q",f"workspace --no-auto-back-and-forth number {n}"),"idle",f"Стол {i}")))
        self.pins=add(top,box(False,7,"pins"))
        for path,cmd,title in (
                ("apps/systemsettings.svg",("settings",),"Настройки"),("apps/text-editor.svg",("mousepad",),"Блокнот"),
                ("apps/dolphin.svg",("thunar",),"Файлы"),("firefox",("firefox",),"Firefox")):
            b=add(self.pins,button("",lambda args=cmd:self.run(*args),"pin",title))
            b.remove(b.get_child())
            src=Path("/usr/share/icons/Tropoklad")/path
            b.add(self.icon(src if src.is_file() else path,17))
        add(top,box(),True)
        self.stat=add(top,button("",self.stat_clicked,"brand"))
        add(top,button("󰅍",lambda:launch("tropo-tools","clipboard"),"","Буфер обмена"))
        self.sound=add(top,button("󰕾",lambda:launch("pavucontrol"),"","Звук"))
        self.sound.connect("scroll-event",lambda w,e:launch("tropo-tools","louder" if e.direction==Gdk.ScrollDirection.UP else "softer"))
        self.media=add(top,button("󰋊",lambda:launch("thunar","computer:///"),"","Диски"))
        self.lang=add(top,button("en",lambda:launch("swaymsg","-q","input","type:keyboard","xkb_switch_layout","next"),"","Alt + Shift"))
        self.net=add(top,button("󰖩",lambda:self.show("link"),"","Сеть и удалённый доступ"))
        self.battery=add(top,button("",lambda:self.show("settings")))
        self.light=add(top,button("󰃠",lambda:launch("tropo-tools","night"),"","Ночной свет"))
        add(top,button("",lambda:launch("swaync-client","-t"),"","Уведомления"))
        add(top,button("󰐥",lambda:self.show("power"),"","Завершение работы"))
        self.clock=button("",lambda:self.show("calendar"),"clock","Календарь")
        self.clock.set_halign(Gtk.Align.CENTER)
        self.clock.set_valign(Gtk.Align.CENTER)
        overlay.add_overlay(self.clock)
        self.panel.show_all()
        self.battery.hide()
        self.stat.hide()
        self.pins.set_visible(self.area.width>=900)
        self.media.set_visible(self.area.width>=830)
        self.light.set_visible(self.area.width>=800)
        for i,b in enumerate(self.ws):b.set_visible(i<(4 if self.area.width<800 else 6))
    def icon(self,source,size):
        theme=Gtk.IconTheme.get_default()
        try:
            if isinstance(source,Path) or str(source).startswith("/"):
                pix=GdkPixbuf.Pixbuf.new_from_file_at_scale(str(source),size,size,True)
            else:
                pix=theme.load_icon(source,size,Gtk.IconLookupFlags.FORCE_SIZE)
        except GLib.Error:
            pix=theme.load_icon("text-x-generic",size,Gtk.IconLookupFlags.FORCE_SIZE)
        image=Gtk.Image.new_from_pixbuf(pix)
        image.set_size_request(size,size)
        image.set_halign(Gtk.Align.CENTER)
        return image
    def shortcuts(self):
        self.desktop=surface(Layer.Layer.BOTTOM,[E.TOP,E.LEFT,E.RIGHT,E.BOTTOM],ns="files")
        self.board=Gtk.Fixed()
        self.desktop.add(self.board)
        self.desktop.connect("button-press-event",self.board_click)
        self.desktop.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.desktop.drag_dest_set(Gtk.DestDefaults.ALL,[],Gdk.DragAction.COPY)
        self.desktop.drag_dest_add_uri_targets()
        self.desktop.connect("drag-data-received",self.drop_files)
        self.slotfile=CFG/"desktop.json"
        try:
            slots=json.loads(self.slotfile.read_text())
            self.slots={n:v for n,v in slots.items() if isinstance(v,int) and 0<=v<1024}
        except (OSError,ValueError,AttributeError):self.slots={}
        base=GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
        self.folder=Path(base) if base and Path(base)!=HOME else HOME/"Рабочий стол"
        self.folder.mkdir(exist_ok=True,parents=True)
        self.links=Path("/usr/share/applications")
        self.pinned=["tropoklad-install" if LIVE else "tropoklad-system","thunar","foot","firefox","tropoklad-chat","tropoklad-community","tropoklad-link"]
        if not (CFG/"icons-ready").exists():
            for app in self.pinned:
                target=self.links/(app+".desktop")
                link=self.folder/target.name
                if target.is_file() and not link.exists() and not link.is_symlink():link.symlink_to(target)
            (CFG/"icons-ready").touch()
        self.monitor=Gio.File.new_for_path(str(self.folder)).monitor_directory(Gio.FileMonitorFlags.NONE,None)
        self.monitor.connect("changed",self.rerender)
        self.recalc=0
        self.drag=None
        self.selected=None
        self.render_grid()
        self.desktop.show_all()
    def rerender(self,*_):
        if self.recalc:GLib.source_remove(self.recalc)
        self.recalc=GLib.timeout_add(180,self.render_grid)
    def render_grid(self):
        self.recalc=0
        self.selected=None
        for child in self.board.get_children():child.destroy()
        self.cell=86
        self.rows=max(1,(self.area.height-36)//self.cell)
        self.colmax=max(1,(self.area.width-36)//self.cell)
        self.active={}
        def order(p):
            if p.stem in self.pinned:return (-1,self.pinned.index(p.stem))
            return (0 if p.is_dir() else 1,p.name.casefold())
        files=sorted((p for p in self.folder.iterdir() if not p.name.startswith(".")),key=order)
        visible=[]
        for i in range(self.rows*self.colmax):
            x=(i//self.rows)*self.cell
            y=(i%self.rows)*self.cell
            if (x+self.cell>self.area.width-self.petw-42 and y+self.cell>self.area.height-self.peth-54):continue
            if (x+self.cell>self.area.width-310 and self.findtop-95<y<self.findtop+self.findheight) and self.showfinds:continue
            visible.append(i)
        self.available=visible
        if len(files)>len(visible):files=files[:max(0,len(visible)-1)]+[self.folder]
        positions={}
        for p in files:
            prior=self.slots.get(p.name)
            if prior in visible and prior not in positions.values():positions[p]=prior
        free=iter(x for x in visible if x not in positions.values())
        for p in files:
            try:cell=positions[p] if p in positions else next(free)
            except StopIteration:break
            self.active[cell]=p
            self.place(p,cell)
        self.board.show_all()
        return False
    def details(self,p):
        default=p.name
        target=p.resolve(strict=False)
        if p==self.folder:return "Все файлы","folder-green",None
        if p.suffix==".desktop" and target.parent==self.links and target.is_file():
            app=GioUnix.DesktopAppInfo.new_from_filename(str(target))
            if app:
                meta={
                    "thunar":("Файлы","folder-green"),"foot":("Терминал",Path("/usr/share/icons/Tropoklad/apps/konsole.svg")),
                    "firefox":("Firefox","firefox"),"tropoklad-link":("Tropo Link","tropoklad-link"),
                    "tropoklad-install":("Установить систему","system-software-install"),
                    "tropoklad-system":("Информация о системе","hwinfo"),"tropoklad-chat":("Тропо","tropo")
                }
                n,ico=meta.get(target.stem,(app.get_display_name(),app.get_string("Icon") or "application-x-executable"))
                return n,ico,app
        if p.is_dir():return default,"folder-green",None
        mime=Gio.content_type_guess(p.name,None)[0]
        names=Gio.content_type_get_icon(mime).get_names()
        name=next((x for x in names if Gtk.IconTheme.get_default().has_icon(x)),"text-x-generic")
        return default,name,None
    def place(self,p,cell):
        try:name,source,app=self.details(p)
        except (RuntimeError,OSError,GLib.Error):name,source,app=p.name,"text-x-generic",None
        w=Gtk.EventBox()
        w.set_visible_window(False)
        w.set_tooltip_text(name)
        w.set_size_request(82,84)
        v=box(True,2,"file")
        v.set_valign(Gtk.Align.START)
        w.add(v)
        image=self.icon(source,48)
        add(v,image)
        l=add(v,label(name,"filename",.5))
        l.set_justify(Gtk.Justification.CENTER)
        l.set_line_wrap(True)
        l.set_lines(2)
        l.set_max_width_chars(10)
        l.set_size_request(80,28)
        l.set_valign(Gtk.Align.START)
        l.set_yalign(0)
        l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        l.set_ellipsize(Pango.EllipsizeMode.END)
        x=3+(cell//self.rows)*self.cell
        y=9+(cell%self.rows)*self.cell
        self.board.put(w,x,y)
        w.add_events(Gdk.EventMask.BUTTON_PRESS_MASK|Gdk.EventMask.BUTTON_RELEASE_MASK|Gdk.EventMask.BUTTON1_MOTION_MASK)
        def pressed(widget,e):
            if self.selected:self.selected.set_name("file")
            self.selected=v
            v.set_name("chosenfile")
            if e.button==3:self.filemenu(p,e);return True
            if e.button!=1:return False
            if e.type==Gdk.EventType.DOUBLE_BUTTON_PRESS:
                self.drag=None
                if app:
                    try:app.launch([],None)
                    except GLib.Error:launch("notify-send","Не удалось открыть",name)
                elif p.suffix==".desktop":launch("mousepad",str(p))
                else:launch("xdg-open",str(p))
            else:self.drag=(e.x_root,e.y_root,False)
            return True
        def moved(widget,e):
            if not self.drag:return False
            ox,oy,active=self.drag
            dx,dy=e.x_root-ox,e.y_root-oy
            if abs(dx)+abs(dy)>7 or active:
                self.drag=(ox,oy,True)
                self.board.move(w,max(0,min(self.area.width-86,int(x+dx))),max(0,min(self.area.height-116,int(y+dy))))
            return True
        def released(widget,e):
            if self.drag and self.drag[2]:
                dest=round((x+e.x_root-self.drag[0]-3)/self.cell)*self.rows+round((y+e.y_root-self.drag[1]-9)/self.cell)
                if dest in self.available:
                    if dest in self.active:self.slots[self.active[dest].name]=cell
                    self.slots[p.name]=dest
                    self.slotfile.write_text(json.dumps(self.slots))
                self.rerender()
            self.drag=None
            return True
        w.connect("button-press-event",pressed)
        w.connect("button-release-event",released)
        w.connect("motion-notify-event",moved)
    def menu_at(self,event,choices):
        m=Gtk.Menu()
        self.context_menu=m
        for name,fn in choices:
            item=Gtk.MenuItem.new_with_label(name)
            item.connect("activate",lambda _,action=fn:action())
            m.append(item)
        m.show_all()
        m.popup_at_pointer(event)
    def filemenu(self,p,event):
        actions=[("Открыть папку",lambda:launch("thunar","--select",str(p))),("Скопировать путь",lambda:work(lambda:sp.run(["wl-copy"],input=str(p).encode())))]
        if p!=self.folder:
            actions.append(("Переименовать",lambda:self.rename(p)))
            actions.append(("В корзину",lambda:launch("gio","trash",str(p))))
        self.menu_at(event,actions)
    def rename(self,p=None,folder=False):
        result=query("fuzzel","--dmenu","--lines=0","--prompt","Название  ","--search",p.name if p else "")
        if not result or "/" in result or result in (".",".."):return
        path=self.folder/result
        if path.exists() or path.is_symlink():launch("notify-send","Имя занято");return
        try:
            if p:p.rename(path)
            elif folder:path.mkdir()
            else:path.touch(exist_ok=False)
        except OSError:launch("notify-send","Нельзя сохранить файл")
    def board_click(self,w,e):
        if self.selected:self.selected.set_name("file");self.selected=None
        if e.button==3:
            self.menu_at(e,[("Новая папка",lambda:self.rename(folder=True)),("Новый файл",self.rename),
                ("Открыть папку рабочего стола",lambda:launch("thunar",str(self.folder))),
                ("Все приложения",lambda:self.show("apps")),("Настройки",lambda:self.show("settings"))])
        return True
    def drop_files(self,widget,context,x,y,data,info,stamp):
        files=data.get_uris()
        def copy():
            for uri in files:
                p=Gio.File.new_for_uri(uri)
                if not p.is_native():continue
                try:p.copy(Gio.File.new_for_path(str(self.folder/p.get_basename())),Gio.FileCopyFlags.NONE,None,None,None)
                except GLib.Error:launch("notify-send","Не удалось скопировать на рабочий стол",p.get_basename())
        work(copy)
        Gtk.drag_finish(context,True,False,stamp)
    def companion(self):
        self.pet=surface(Layer.Layer.BOTTOM,[E.RIGHT,E.BOTTOM],min(28,self.area.height//33),ns="assistant")
        Layer.set_keyboard_mode(self.pet,Layer.KeyboardMode.ON_DEMAND)
        desk=Gtk.Fixed()
        desk.set_name("desk")
        frame=box(True,0,"desk")
        desk.set_name("pixelart")
        add(frame,desk)
        self.pet.add(frame)
        px=self.pixel
        def put(w,x,y,width,height):
            w.set_size_request(round(width*px),round(height*px))
            desk.put(w,round(x*px),round(y*px))
            return w
        def click(w,cb):
            ev=Gtk.EventBox()
            ev.set_visible_window(False)
            ev.add(w)
            ev.connect("button-release-event",lambda *_:cb())
            return ev
        base=GdkPixbuf.Pixbuf.new_from_file(str(ASSET/"desk.png"))
        back=base.scale_simple(self.petw,self.peth,GdkPixbuf.InterpType.NEAREST)
        desk.put(Gtk.Image.new_from_pixbuf(back),0,0)
        self.hero=GdkPixbuf.Pixbuf.new_from_file(str(ASSET/"hero.png"))
        self.sprite=Gtk.Image()
        char=click(self.sprite,lambda:self.show("chat"))
        char.set_tooltip_text("Диалог с Тропо   ·   Win + Shift + A")
        put(char,88,0,40,72)
        screen=box(True,6,"monitor")
        self.petmsg=label("Привет, я Тропо","monitortitle",0)
        self.petmsg.set_ellipsize(Pango.EllipsizeMode.END)
        self.petmsg.set_max_width_chars(23)
        add(screen,self.petmsg)
        self.petbody=label("","monitorbody",0,28)
        self.petbody.set_lines(5)
        self.petbody.set_ellipsize(Pango.EllipsizeMode.END)
        self.petbody.set_yalign(0)
        add(screen,self.petbody,True)
        buttons=add(screen,box(False,4))
        add(buttons,button("Система",lambda:self.show("system"),"monitorbtn"))
        add(buttons,button("Диктовка",self.toggle_mic,"monitorbtn"))
        add(buttons,button("Диалог ↗",lambda:self.show("chat"),"monitorbtn"),False,True)
        put(screen,6,6,80,50)
        gauges=box(True,0,"gauges")
        self.stats=[]
        for title in ("Проц","Видео","Память","Диск"):
            line=add(gauges,box(True,1,"meter"),True)
            head=add(line,box(False,1))
            add(head,label(title,"sensor"),True)
            temp=add(head,label("","heat"))
            val=add(head,label("—","sensorvalue"))
            val.set_width_chars(5)
            val.set_xalign(1)
            blocks=add(line,box(False,2))
            blocks.set_homogeneous(True)
            bars=[add(blocks,box(False,0,"unlit"),True) for _ in range(10)]
            self.stats.append((temp,val,bars))
        put(gauges,90,3,36,26)
        self.letter=Gtk.Entry()
        self.letter.set_name("letter")
        self.letter.set_width_chars(8)
        self.letter.set_placeholder_text("Напиши Тропо…")
        self.letter.set_max_length(1000)
        self.letter.connect("activate",self.pet_ask)
        self.letter.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY,"go-next-symbolic")
        self.letter.connect("icon-release",lambda *_:self.pet_ask(self.letter))
        self.letter.connect("key-press-event",self.key_pet)
        put(self.letter,4,64,86,7)
        self.frame=0
        self.animate()
        self.pet.show_all()
        if (CFG/"pet.hidden").exists() or self.area.width<550:self.pet.hide()
        if self.showfinds:self.finds_panel()
    def key_pet(self,w,e):
        if e.keyval==Gdk.KEY_Escape:
            self.pet.set_focus(None)
            Layer.set_keyboard_mode(self.pet,Layer.KeyboardMode.NONE)
            GLib.timeout_add(100,lambda:Layer.set_keyboard_mode(self.pet,Layer.KeyboardMode.ON_DEMAND))
            return True
        return False
    def pet_ask(self,entry):
        msg=entry.get_text().strip()
        if not msg or self.asking or self.voice.busy:return
        entry.set_text("")
        self.history.append(("ВЫ",msg))
        self.asking=True
        self.pending=False
        self.status="Тропо думает…"
        work(self.answer,"ask",msg)
    def finds_panel(self):
        self.finds=surface(Layer.Layer.BOTTOM,[E.TOP,E.RIGHT],ns="finds")
        Layer.set_margin(self.finds,E.TOP,self.findtop)
        Layer.set_margin(self.finds,E.RIGHT,9)
        root=box(True,10,"finds")
        root.set_size_request(274,self.findheight)
        head=add(root,box(False,9))
        add(head,self.icon("tropo",25))
        add(head,label("Находки","findtitle"),True)
        add(head,button("↗",lambda:self.run("term","tropo","finds"),"mini","Открыть ленту"))
        self.feed=add(root,box(True,10),True)
        self.finds.add(root)
        self.finds.show_all()
        work(self.fetch_finds)
    def fetch_finds(self):
        try:data=json.loads(query("tropo","finds","--json","--note","-n","20"))
        except (ValueError,TypeError):data={}
        dispatch(self.paint_finds,data)
    def paint_finds(self,data):
        if not self.showfinds:return
        for child in self.feed.get_children():child.destroy()
        rows=data.get("finds",[]) if isinstance(data,dict) else []
        if rows:
            self.feed.set_valign(Gtk.Align.FILL)
            content=box(True,8)
            for item in rows:
                add(content,label(str(item.get("title",""))[:80],"mint",wrap=26))
                add(content,label(str(item.get("note",""))[:200],"findnote",wrap=27))
                add(content,Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
            add(self.feed,viewport(content,self.findheight-100),True)
        else:
            self.feed.set_valign(Gtk.Align.CENTER)
            add(self.feed,label("Пока пусто","findempty",.5))
            reason=data.get("note") or "Когда в ленте появятся находки, вы увидите их здесь."
            line=add(self.feed,label(reason,"findnote",.5,31))
            line.set_justify(Gtk.Justification.CENTER)
        self.feed.show_all()
    def animate(self):
        self.frame=(self.frame+1)%96
        if self.voice.busy:row,index=2,self.frame%6
        elif self.asking:row,index=0,self.frame%8
        elif self.pending:row,index=2,(self.frame//4)%6
        elif self.frame in range(76,92):row,index=5,(self.frame-76)//4
        else:row,index=6,0
        if getattr(self,"pose",None)==(row,index):return True
        self.pose=(row,index)
        sprite=self.hero.new_subpixbuf(index*40,row*72,40,72)
        self.sprite.set_from_pixbuf(sprite.scale_simple(round(40*self.pixel),self.peth,GdkPixbuf.InterpType.NEAREST))
        return True
    def watch(self):
        while True:
            try:
                # Один событийный сокет Sway. Служебные команды не идут из заголовков программ.
                with sp.Popen(["swaymsg","-m","-r","-t","subscribe",'["workspace","input","window","output"]'],
                               stdout=sp.PIPE, text=True) as watcher:
                    for raw in watcher.stdout:
                        if not self.busy:
                            self.busy=True
                            GLib.idle_add(self.refresh)
            except OSError:
                pass
            time.sleep(2)
    def refresh(self):
        self.busy=False
        work(self.read_sway)
        return False
    def read_sway(self):
        try:
            rows=json.loads(query("swaymsg","-r","-t","get_workspaces"))
            inputs=json.loads(query("swaymsg","-r","-t","get_inputs"))
            tree=json.loads(query("swaymsg","-r","-t","get_tree"))
            def focused(n):
                if n.get("focused"):return n.get("name","") if n.get("type")=="con" else ""
                for child in n.get("nodes",[])+n.get("floating_nodes",[]):
                    answer=focused(child)
                    if answer:return answer
                return ""
            lang=next((k.get("xkb_active_layout_index",0) for k in inputs if k.get("type")=="keyboard"),0)
            dispatch(self.set_sway,rows,lang,focused(tree))
        except (ValueError,TypeError):
            pass
    def set_sway(self,rows,lang,title):
        self.lang.set_label(("en","ru","uk")[lang%3])
        present={w["num"] for w in rows}
        self.cur_ws=next((w["num"] for w in rows if w["focused"]),1)
        for i,b in enumerate(self.ws,1):
            b.set_name("selected" if i==self.cur_ws else "occupied" if i in present else "idle")
            b.set_visible(i<=(4 if self.area.width<800 else 6) or i in present)
    def stats_read(self):
        ticks=[int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
        total=sum(ticks)
        idle=sum(ticks[3:5])
        cpu=100*(1-(idle-self.previous[1])/max(1,total-self.previous[0]))
        self.previous=(total,idle)
        mem={x[0]:int(x[1]) for x in map(str.split,Path("/proc/meminfo").read_text().splitlines())}
        ram=100*(1-mem["MemAvailable:"]/mem["MemTotal:"])
        v=os.statvfs("/")
        disk=100*(1-v.f_bavail/max(v.f_blocks,1))
        gpu=None
        heat={}
        for path in Path("/sys/class/hwmon").glob("hwmon*"):
            try:
                sensor=(path/"name").read_text().strip()
                item={"k10temp":"cpu","coretemp":"cpu","zenpower":"cpu","amdgpu":"gpu","nouveau":"gpu","nvme":"disk","drivetemp":"disk"}.get(sensor)
                if item:
                    temp=int((path/"temp1_input").read_text().strip())/1000
                    if 0<temp<140:heat[item]=round(temp)
            except (OSError,ValueError):pass
        for path in Path("/sys/class/drm").glob("card[0-9]*/device/gpu_busy_percent"):
            try:gpu=round(float(path.read_text().strip()))
            except (OSError,ValueError):pass
        for (t,label_,blocks),v,k in zip(self.stats,(cpu,gpu,ram,disk),("cpu","gpu","ram","disk")):
            t.set_text(f"{heat[k]}°" if k in heat else "")
            if v is not None:v=max(0,min(100,round(v)))
            label_.set_text(f"{v}%" if v is not None else "—")
            lit=max(1,round(v/10)) if v else 0
            for i,bar in enumerate(blocks):bar.set_name("lit" if i<lit else "unlit")
    def sensors(self):
        out=query("wpctl","get-volume","@DEFAULT_AUDIO_SINK@")
        gain=re.search(r"(\d+\.\d+)",out)
        sound="󰝟" if "MUTED" in out else "󰕾 "+str(round(float(gain[1])*100))+"%" if gain else "󰕾"
        ip=read_ip()
        battery=""
        for path in Path("/sys/class/power_supply").glob("BAT*/capacity"):
            try:battery="󰁹 "+path.read_text().strip()+"%"
            except OSError: pass
        def put():
            self.sound.set_label(sound[0]);self.sound.set_tooltip_text(sound)
            self.net.set_label("󰖪" if ip=="Нет сети" else "󰖩")
            self.net.set_tooltip_text(ip)
            self.battery.set_visible(bool(battery))
            self.battery.set_label(battery)
        dispatch(put)
    def update(self):
        now=datetime.datetime.now()
        self.clock.set_label(now.strftime("%H:%M"))
        if self.timer%3==0: work(self.sensors)
        if self.timer%15==0: work(self.read_sway)
        self.timer+=1
        self.stats_read()
        self.record=(RUN/"tropoklad-record").exists()
        remote=Path("/run/tropo-link/viewing").exists()
        live_mic=Path("/run/tropo-link/speaking").exists()
        status="  ".join(x for x in ("● REC" if self.record else "","● LINK" if remote else "","● MIC" if live_mic else "",self.recording) if x)
        self.stat.set_visible(bool(status))
        self.stat.set_label(status)
        if self.showfinds and self.timer%180==0:work(self.fetch_finds)
        self.petmsg.set_text(self.recording or ("Вы   ·   "+self.history[-2][1][:60] if len(self.history)>1 and self.history[-1][0]=="ТРОПО" else "Т Р О П О   /   "+EDITION.upper()))
        self.petbody.set_text("Разбираю вопрос…" if self.asking else self.history[-1][1][:250] if self.history and self.history[-1][0]=="ТРОПО" else "Привет, я Тропо. Спроси меня о системе или зажми Win + H для диктовки.")
        return True
    def stat_clicked(self):
        if self.voice.busy:self.voice.stop()
        elif self.record:launch("tropo-tools","record")
        else:self.show("link")
    def ipc(self):
        path=RUN/"tropo-shell.sock"
        path.unlink(missing_ok=True)
        self.sock=socket.socket(socket.AF_UNIX)
        self.sock.bind(str(path))
        path.chmod(0o600)
        self.sock.listen(16)
        def loop():
            while True:
                conn,_=self.sock.accept()
                with conn:
                    conn.settimeout(1)
                    try:
                        peer=struct.unpack("3i",conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                        if peer[1]!=os.getuid():continue
                        cmd=conn.recv(256).decode("utf-8","ignore").strip()
                        dispatch(self.handle,cmd)
                    except OSError:pass
        work(loop)
    def handle(self,cmd):
        if cmd=="listen":self.voice.begin("chat" if self.page=="chat" else "pet" if self.letter.has_focus() else "type")
        elif cmd=="heard":self.voice.stop()
        elif cmd=="cancel":self.voice.stop(True)
        elif cmd=="palette":self.palette();self.show("themes",True)
        elif cmd=="reload":launch("swaymsg","reload");launch("systemctl","--user","restart","tropo-shell")
        elif cmd=="hide":self.close()
        elif cmd in PAGES:self.show(cmd)
    def close(self):
        if self.field and self.page=="chat":self.draft=self.field.get_text()
        if self.popup:self.popup.destroy()
        self.page=""
        self.popup=self.field=self.micbutton=None
    def key(self,w,e):
        if e.keyval==Gdk.KEY_Escape:
            if self.voice.busy:self.voice.stop(True)
            self.close()
            return True
        if self.page in ("apps","menu") and e.keyval in (Gdk.KEY_Down,Gdk.KEY_Up) and self.field.has_focus():
            item=self.listbox.get_selected_row()
            if item:
                i=(item.get_index()+(1 if e.keyval==Gdk.KEY_Down else -1))%len(self.listbox.get_children())
                row=self.listbox.get_row_at_index(i)
                self.listbox.select_row(row)
                self.appscroll.get_vadjustment().clamp_page(row.get_allocation().y,row.get_allocation().y+row.get_allocated_height())
            return True
        return False
    def run(self,*args):
        if args[0] in PAGES:
            self.show(args[0],True)
        elif args[0]=="install":
            self.close()
            launch("foot","-T","Установка Тропоклад OS","tropo-install-desktop")
        elif args[0]=="term":
            self.close()
            launch("foot","--hold","-T","Тропоклад",*args[1:])
        else:
            self.close()
            launch(*args)
    def show(self,page,force=False):
        if page==self.page and not force:
            self.close()
            return
        self.close()
        self.page=page
        self.area=Gdk.Display.get_default().get_monitor(0).get_geometry()
        self.width=min(590,self.area.width-60)
        self.room=max(260,min(520,self.area.height-210))
        self.popup=surface(Layer.Layer.OVERLAY,[],keyboard=True,ns="menu")
        self.popup.connect("key-press-event",self.key)
        root=box(True,14,"card")
        root.set_size_request(self.width,-1)
        self.popup.add(root)
        row=add(root,box(False,12))
        if page!="menu":add(row,button("‹",lambda:self.show("menu"),"tile","Главное меню"))
        head=add(row,box(True,3),True)
        add(head,label("Т Р О П О К Л А Д    /    "+EDITION.upper()+("    •    LIVE" if LIVE else ""),"tag"))
        add(head,label(PAGES[page],"title"))
        add(row,button("×",self.close,"tile","Закрыть   ·   Esc"))
        body=box(True,9)
        if page in ("menu","apps","chat","dictated"):
            add(root,body,True)
        else:
            add(root,viewport(body,self.room),True)
        getattr(self,"page_"+page)(body)
        self.popup.show_all()
        if self.field:self.field.grab_focus()
        if page in ("menu","apps"):self.search()
        if page=="chat":self.scroll_end()
    def row(self,b,items):
        r=add(b,box(False,7))
        r.set_homogeneous(True)
        for text,cmd in items:
            add(r,button(text,lambda args=cmd:self.run(*args),"tile"),True)
    def links(self,b,items):
        for head,sub,cmd,icon in items:
            add(b,tile(head,sub,lambda args=cmd:self.run(*args),icon))
    def page_menu(self,b):
        self.launcher(b,False)
    def page_apps(self,b):
        self.launcher(b,True)
    def launcher(self,b,full):
        self.field=add(b,Gtk.Entry())
        self.field.set_placeholder_text("Поиск приложений и команд…")
        self.field.connect("changed",lambda *_:self.search())
        self.field.connect("activate",lambda *_:self.pick(self.listbox.get_selected_row()))
        if not full and self.room>=320:
            self.row(b,[("  Терминал",("foot",)),("󰖟  Браузер",("firefox",)),("󰉋  Файлы",("thunar",))])
            self.row(b,[("󰒓  Система",("system",)),("󰍬  Тропо",("chat",)),("󰒓  Настройки",("settings",))])
        self.listbox=Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.connect("row-activated",lambda _,row:self.pick(row))
        self.appscroll=add(b,viewport(self.listbox,self.room-(175 if not full and self.room>=320 else 74)))
        self.apps=sorted([a for a in Gio.AppInfo.get_all() if a.should_show()],key=lambda a:a.get_display_name().casefold())
    def search(self):
        needle=self.field.get_text().casefold().strip()
        for row in self.listbox.get_children():self.listbox.remove(row)
        commands=[("Поговорить с Тропо","Win + Shift + A",("chat",)),("Приложения","Win + Alt + Пробел",("apps",)),
          ("Настройки рабочего стола","Win + Shift + S",("settings",)),("Горячие клавиши","Win + /",("keys",)),
          ("Сообщество","Чаты и вычисления",("tropo-community",)),
          ("Tropo Link","Удалённый доступ",("link",)),("Проверка и восстановление","Система",("system",)),
          ("Оформление","Палитры Omarchy",("themes",)),("Снимок области","Print",("tropo-tools","region")),
          ("Извлечь текст с экрана","Alt + Print",("tropo-tools","ocr")),("Запись экрана","Ctrl + Print",("tropo-tools","record")),
          ("Звук и микрофон","Win + Shift + M",("pavucontrol",)),("Управление питанием","Win + Esc",("power",))]
        if LIVE:commands.insert(0,("Установить на диск","Тропоклад OS",("install",)))
        choices=[]
        if needle or self.page=="menu":
            choices.extend((n,h,c,None) for n,h,c in commands if needle in (n+" "+h).casefold())
        for app in self.apps:
            if needle in (app.get_display_name()+" "+app.get_executable()+" "+(app.get_description() or "")).casefold():
                choices.append((app.get_display_name(),Path(app.get_executable()).name,app,app.get_icon()))
        for name,hint,cmd,icon in choices[:100]:
            row=Gtk.ListBoxRow()
            line=box(False,12)
            line.set_border_width(7)
            if icon:add(line,Gtk.Image.new_from_gicon(icon,Gtk.IconSize.LARGE_TOOLBAR))
            else:add(line,label(" › ","large"))
            add(line,cliplabel(label(name),32),True)
            add(line,cliplabel(label(hint,"micro"),22))
            row.add(line)
            row.action=cmd
            self.listbox.add(row)
        self.listbox.show_all()
        if choices:self.listbox.select_row(self.listbox.get_row_at_index(0))
    def pick(self,row):
        if not row:return
        action=row.action
        if isinstance(action,tuple):self.run(*action)
        else:
            self.close()
            try:action.launch([],None)
            except GLib.Error:launch("notify-send","Не удалось открыть приложение",action.get_display_name())
    def page_system(self,b):
        if LIVE:
            self.links(b,[("Установить систему на диск","Копирование с ISO без загрузки пакетов",("install",),"󰋊")])
        self.links(b,[("Проверить компьютер","Состояние, журнал и рекомендации",("term","tropo","status"),"󰄬"),
                      ("Параметры компьютера","Память, графика и подбор модели",("term","tropo","pc"),"󰍛"),
                      ("Центр Тропо","Диагностика, программы и поручения",("/usr/lib/tropo/window",),"󱐋"),
                      ("История изменений","Действия Тропо и их номера",("term","tropo","changes"),"󰋚"),
                      ("Вернуть как было","Показать изменения и выбрать номер",("term","tropo-manage","undo"),"󰑓"),
                      ("Снимки системы","Btrfs и Snapper на установленной системе",("term","sudo","tropo","snapshots"),"󰆓"),
                      ("Управление пакетами","Поиск и установка из Arch",("term","tropo-manage","packages"),"󰏖"),
                      ("Обновления","Проверить пакеты и обновить систему",("term","tropo-manage","update"),"󰚰")])
    def page_settings(self,b):
        add(b,label("Рабочий стол","tag"))
        self.row(b,[("Палитра",("themes",)),("Клавиши",("keys",)),("Мониторы",("displays",))])
        self.row(b,[("Wi-Fi и LAN",("term","nmtui")),("Звук",("pavucontrol",)),("Bluetooth",("blueman-manager",))])
        self.row(b,[("Tropo Link",("link",)),("Ночной свет",("tropo-tools","night")),("Сеть",("nm-connection-editor",))])
        add(b,label("Диктовка   /   Telegram TinyASR","tag"))
        row=add(b,box(False,6))
        for lang,text in (("ru","Русский"),("uk","Українська"),("en","English")):
            def select(code=lang):
                voice.LANG.write_text(code)
                self.show("settings",True)
            add(row,button(text,select,"primary" if voice.language()==lang else "tile"),True)
        def switch(path,pet=False):
            if path.exists():path.unlink()
            else:path.touch()
            if pet:self.pet.set_visible(not path.exists())
            elif path.exists():self.voice.stop(True)
            self.show("settings",True)
        add(b,button("Включить диктовку" if voice.MUTED.exists() else "Выключить диктовку",lambda:switch(voice.MUTED),"tile"))
        add(b,label("Модели и помощник","tag"))
        self.row(b,[("Добавить ключ",("term","tropo-manage","key")),("Локальная модель",("term","tropo-manage","model"))])
        self.row(b,[("Выбрать режим ответов",("term","tropo-manage","provider")),("Журнал Тропо",("term","tropo","changes"))])
        path=CFG/"pet.hidden"
        add(b,button("Показать Тропо" if path.exists() else "Скрыть Тропо на рабочем столе",lambda:switch(path,True),"tile"))
        self.row(b,[("История буфера",("tropo-tools","clipboard")),("Очистить и отключить",("tropo-tools","clear-clipboard"))])
        self.row(b,[("Запись экрана",("tropo-tools","record")),("Снимок",("tropo-tools","region")),("Текст с экрана",("tropo-tools","ocr"))])
    def page_themes(self,b):
        add(b,label("Панель, меню, границы окон и новые терминалы","sub"))
        paths=sorted(THEMES.glob("*/colors.toml"),key=lambda x:(x.parent.name!="tropoklad",str(x)))
        for p in paths:
            n=p.parent.name
            c=tomllib.loads(p.read_text())
            btn=add(b,button("",lambda t=n:launch("tropo-theme",t),"tile"))
            btn.remove(btn.get_child())
            r=box(False,10)
            add(r,label(name_theme(n),"mint" if n==self.theme else ""),True)
            if n==self.theme:add(r,label("Выбрано","sub"))
            for k in ("green","cyan","blue","red","accent","foreground"):
                l=add(r,label())
                l.set_markup('<span foreground="'+c.get(k,c["accent"])+'" size="x-large">●</span>')
            btn.add(r)
    def page_displays(self,b):
        for output in json.loads(query("swaymsg","-r","-t","get_outputs") or "[]"):
            name=output["name"]
            if not re.fullmatch(r"[\w.-]+",name):continue
            add(b,label(f"{name}   ·   {output['rect']['width']} × {output['rect']['height']}","headline"))
            targets=["1280x720","1600x900","1920x1080","2560x1440"] if name.startswith("HEADLESS") else list(dict.fromkeys(f"{m['width']}x{m['height']}" for m in output["modes"]))
            for mode in targets[:18]:
                cmd="mode --custom " if name.startswith("HEADLESS") else "mode "
                add(b,button(mode,lambda n=name,c=cmd,m=mode:self.run("swaymsg","output",n,c+m),"tile"))
            self.row(b,[(v+"×",("swaymsg","output",name,"scale",v)) for v in ("1","1.25","1.5","2")])
    def page_link(self,b):
        ip=read_ip().split("  ·  ")[0]
        address=f"https://{ip}:8443" if ip!="Нет сети" else "Подключите сеть"
        add(b,label("Адрес для Tropo Link","tag"))
        l=add(b,label(address,"headline"))
        l.set_selectable(True)
        add(b,label("Откройте адрес на другом устройстве в вашей локальной сети. При первом входе сверьте отпечаток сервера.","sub",wrap=56))
        cert=Path("/var/lib/tropo-link/fingerprint")
        if cert.is_file():
            l=add(b,label(cert.read_text().strip(),"micro",wrap=49))
            l.set_selectable(True)
        add(b,label("Владелец   tropo          SSH   22          HTTPS   8443","micro"))
        self.links(b,[("Размер экрана","Выбрать разрешение и масштаб",("displays",),"󰍹"),
                      ("Звук и микрофон","Источники и устройства вывода",("pavucontrol",),"󰕾"),
                      ("Отключить всех клиентов","Завершить сеансы и сбросить их авторизацию",("term","sudo","systemctl","restart","tropo-web"),"󰤭")])
    def page_keys(self,b):
        for heading,items in (
            ("Главное",[("Alt + Tab","Окна на всех столах"),("Win + Пробел","Меню и поиск"),("Win + Alt + Пробел","Все приложения"),("Win + H","Диктовка, держите клавиши"),("Win + Shift + A","Спросить Тропо"),("Win + Shift + S / W","Настройки / оформление"),("Win + /","Эта памятка"),("Win + Esc","Завершение работы"),("Win + Ctrl + L","Заблокировать")]),
            ("Приложения",[("Win + Enter","Терминал"),("Win + Shift + Enter","Браузер"),("Win + Shift + F / N","Файлы / текстовый редактор"),("Win + Shift + T / M","Монитор ресурсов / звук"),("Win + V","История буфера"),("Alt + Shift","Смена раскладки")]),
            ("Мозаика",[("Win + 1 … 0","Рабочий стол 1 … 10"),("Win + Shift + 1 … 0","Переместить окно"),("Win + Tab","Следующий стол"),("Win + стрелки","Фокус окна"),("Win + Shift + стрелки","Переместить окно"),("Win + Ctrl + стрелки","Другой монитор"),("Win + J / L","Разделение / режим раскладки"),("Win + F / T","На весь экран / плавающее окно"),("Win + Q / W","Закрыть окно"),("Win + Alt + S / Win + S","Спрятать / вернуть окно"),("Win + − / =","Ширина, с Shift — высота"),("Win + мышь","Перемещение и размер")]),
            ("Снимки и видео",[("Print / Shift + Print","Область / весь экран"),("Alt + Print","Текст с экрана"),("Ctrl + Print","Начать или остановить запись")])):
            add(b,label(heading,"tag"))
            for keys,desc in items:
                row=add(b,box(False,10))
                add(row,label(keys,"micro"),True)
                add(row,label(desc))
    def page_power(self,b):
        options=[("Заблокировать",("tropo-tools","lock")),("Сон",("systemctl","suspend")),
              ("Выйти из сеанса",("swaymsg","exit")),("Перезагрузить",("systemctl","reboot")),
              ("Выключить",("systemctl","poweroff"))]
        if EDITION=="server":
            options=[("Заблокировать",("tropo-tools","lock")),("Перезапустить сеанс",("swaymsg","exit")),
                     ("Перезагрузить",("term","sudo","systemctl","reboot")),("Выключить",("term","sudo","systemctl","poweroff"))]
        for name,cmd in options:
            btn=add(b,button(name,lambda:None,"tile"))
            def confirm(w,c=cmd,t=name):
                if t=="Заблокировать" or w.get_name()=="danger":self.run(*c)
                else:
                    w.set_name("danger")
                    w.set_label(t+"?   Нажмите ещё раз")
            btn.connect("clicked",confirm)
    def page_calendar(self,b):
        now=datetime.date.today()
        add(b,label(now.strftime("%A, %d %B %Y"),"headline"))
        for line in calendar.month(now.year,now.month).splitlines()[1:]:
            add(b,label(line,"large",.5))
        add(b,button("Уведомления",lambda:self.run("swaync-client","-t"),"tile"))
        add(b,button("Напомнить через…",lambda:self.show("chat"),"tile"))
    def page_chat(self,b):
        area=box(True,10)
        self.scroll=add(b,viewport(area,max(105,self.room-178)))
        if not self.history:
            add(area,label("С чего начнём?","headline"))
            add(area,label("Можно открыть программу, сменить рабочий стол или поставить таймер. Для свободного разговора добавьте ключ API или выберите локальную модель.","sub",wrap=53))
        for who,line in self.history:
            r=add(area,box(True,5,"line"))
            add(r,label(who,"tag"))
            l=add(r,label(line,wrap=52))
            l.set_selectable(True)
        if self.pending:
            row=add(b,box(False,8))
            add(row,button("Подтвердить",lambda:self.ask("yes"),"primary"),True)
            add(row,button("Отмена",lambda:self.ask("no"),"tile"),True)
        elif not self.asking:
            row=add(b,box(False,7))
            for s in ("Открой терминал","Стол 2","Таймер на 5 минут"):
                add(row,button(s,lambda t=s:self.field.set_text(t),"mini"),True)
        else:add(b,label("Тропо думает…","mint"))
        row=add(b,box(False,7))
        self.field=add(row,Gtk.Entry(),True)
        self.field.set_placeholder_text("Напишите или удерживайте Win + H")
        self.field.set_text(self.draft)
        self.field.set_position(-1)
        self.field.connect("activate",lambda *_:self.ask())
        self.micbutton=add(row,button("■" if self.voice.busy else "󰍬",self.toggle_mic,"tile","Начать или закончить диктовку"))
        add(row,button("Отправить",self.ask,"primary"))
        add(b,label("Распознавание голоса на этом ПК   ·   TinyASR / "+voice.language().upper(),"micro"))
    def scroll_end(self):
        def bottom():
            if self.page=="chat":
                adj=self.scroll.get_vadjustment()
                adj.set_value(adj.get_upper()-adj.get_page_size())
            return False
        GLib.timeout_add(60,bottom)
    def ask(self,word="ask"):
        if self.asking or self.voice.busy:return
        msg=self.field.get_text().strip()
        if word=="ask" and not msg:return
        if word=="ask":
            msg=msg[:3000]
            self.history.append(("ВЫ",msg))
            self.field.set_text("")
        else:self.history.append(("ВЫ","Подтвердить" if word=="yes" else "Отмена"))
        self.asking=True
        self.pending=False
        self.status="Тропо думает…"
        self.show("chat",True)
        work(self.answer,word,msg)
    def answer(self,word,msg):
        try:
            cmd=["/usr/lib/tropo/malysh","--json",word]+([msg] if word=="ask" else [])
            proc=sp.run(cmd,stdout=sp.PIPE,text=True,timeout=185)
            data=json.loads(proc.stdout.splitlines()[0])
            text=data["text"] or "Готово."
            pending=bool(data.get("ask"))
        except (OSError,ValueError,KeyError,IndexError,sp.SubprocessError):
            text="Ответить не получилось. Проверьте подключение в настройках Тропо."
            pending=False
        def put():
            self.asking=False
            self.status=text.splitlines()[0][:64]
            self.pending=pending
            self.history.append(("ТРОПО",text[:12000]))
            self.history=self.history[-30:]
            if self.page=="chat" or pending:self.show("chat",True)
        dispatch(put)
    def toggle_mic(self):
        if self.voice.busy:self.voice.stop()
        else:
            if self.page!="chat":self.show("chat")
            self.voice.begin("chat")
    def setvoice(self,state):
        self.recording={"record":"● Слушаю","wait":"TinyASR   ·   разбираю речь","":""}[state]
        if self.micbutton:self.micbutton.set_label("■" if state else "󰍬")
        if self.toast:self.toast.destroy();self.toast=None
        if state:
            self.toast=surface(Layer.Layer.OVERLAY,[E.TOP],48,ns="voice")
            r=box(False,12,"toast")
            self.toast.add(r)
            add(r,label(self.recording,"mint"))
            if state=="record":add(r,button("Готово",self.voice.stop,"tile"))
            add(r,button("Отмена",lambda:self.voice.stop(True),"mini"))
            self.toast.show_all()
        self.update()
    def said(self,target,text,error):
        if error:
            self.status=error
            launch("notify-send","Голосовой ввод",error)
            return
        if target=="pet":
            self.letter.set_text((self.letter.get_text()+" "+text).strip())
            self.letter.set_position(-1)
        elif target=="chat":
            if self.page!="chat":self.show("chat")
            self.field.set_text((self.field.get_text()+" "+text).strip())
            self.field.set_position(-1)
        else:
            self.transcript=text
            self.show("dictated",True)
    def page_dictated(self,b):
        add(b,label("Проверьте текст перед вставкой в активное окно.","sub"))
        self.field=add(b,Gtk.Entry())
        self.field.set_text(self.transcript)
        self.field.set_position(-1)
        self.field.connect("activate",lambda *_:self.insert("type"))
        row=add(b,box(False,8))
        add(row,button("Вставить",lambda:self.insert("type"),"primary"),True)
        add(row,button("Скопировать",lambda:self.insert("copy"),"tile"),True)
        add(row,button("В диалог",lambda:self.insert("chat"),"tile"),True)
    def insert(self,action):
        text=" ".join(self.field.get_text().split())
        self.close()
        if not text:return
        if action=="chat":self.said("chat",text,"")
        elif action=="copy":work(lambda:sp.run(["wl-copy"],input=text.encode()))
        else:
            def paste():
                time.sleep(.22)
                sp.run(["wtype","-s","100","-","-s","90"],input=text.encode(),timeout=10)
            work(paste)
PAGES=dict(menu="Меню",apps="Приложения",chat="Тропо",system="Система",power="Завершение работы",
           keys="Горячие клавиши",settings="Настройки",link="Tropo Link",themes="Оформление",
           dictated="Диктовка",calendar="Календарь",displays="Мониторы")
if __name__=="__main__":
    desk=Desk()
    Gtk.main()

