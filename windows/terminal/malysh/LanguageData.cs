namespace Tropo.Terminal;

static class LanguageData
{
    // Начала слов, включая запись без диакритики. Остальные алфавиты и знаки
    // отличаем целиком, поэтому не нужны отдельные словари для греческого,
    // китайского, японского, корейского и арабского интерфейсов.
    public const string Risk = @"
        losch loesch entfern leeren beseitig bereinig kauf einkauf erwerb bezahl zahl bestell kostenpflichtig absend senden abschick verschick formatier deinstall zurucksetz zuruecksetz
        elimin borr suprim vacia limpi compra paga pago pagu abon envia envie envio manda mande formate desinstal quitar restablec reinici reestablec
        supprim effac vidang vider nettoy retirer achet pay regl envoy exped format desinstall reinitialis retablir
        rimuov cancell svuot pulisc pulir acquist invia invio spedis disinstall ripristin azzer
        exclui exclua apag remov esvazi limp adquir remet redefin restaur
        usun skasuj wymaz wyczys oprozn kup zaplac oplac wysl nadaj sformat odinstal zreset przywroc wyzeruj usuw czysc
        silin silme temizle satin odeyin odeme gonder yolla bicimlendir kaldir sifirla
        verwijder wissen leeg opschon schoonmak kopen betaal betal verzend verstuur stuur formatter terugzett opnieuw herstellen
        видал вилуч витерт стерти знищ очистити очищенн придба купити сплат оплатити надисл надісл наслати форматув деинстал скинут скидан
        изтри премах изчист изпраз купи закуп плати заплат изпрат формати нулира възстанов възвърн
        обриш избрис избриш уклон очисти пошал посла форматир ресету поновно obrisi izbrisi ukloni ocisti kupi plati posalji deinstaluj resetuj
        выдал сцерц ачысц купиц аплац заплац адпра дасла фармат скіну скину
        odstran smaz vymaz vycist vyprazdn koup zakoup zaplat odesl odesi poslat naformat resetov obnovit
        zmaz kupit odosla
        sterg golir goleste curat cumpar platesc plateste plata achit trimit expedia dezinstal reset restabil
        torol torles eltavolit urit tisztit vasarol vasarlas vetel fizet kuld formaz alaphelyzet
        borttag rader rens tomma kop skick formater avinstaller aterstall nollstall
        slet fjern ryd tomme kob send afinstaller nulstil gendan
        kjop tilbakestill gjenopprett
        poist tyhjenn pyyhi osta maksa lahet alusta asennuksen palaut nollaa
        hapus bersih belikan bayar kirim copot xoa mua thanhtoan salji izbri uklon iztrii iztriy platit";

    // «Удалить» и «удалить программу» на других языках: такое нажимает только человек. Без диакритики, начала слов.
    // Похожих на чужие мирные слова здесь нет: cancell это и английское cancelled, поэтому оно ниже целым словом.
    public const string Erase = @"
        losch loesch entfern deinstal desinstal disinstal dezinstal odinstal avinstal afinstal uninstal elimin borra suprim supprim effac rimuov exclui apaga
        usun skasuj wymaz silme silin kaldir verwijder odstran smaz vymaz zmaz sterg torol torles eltavolit radera borttag slett slet fjern poist hapus obrisi izbris ukloni
        видалит видален вилуч стерти изтри изтрий премахн избриш избрис обриш выдаліц";
    public const string EraseWords = "sil wis wissen cancella cancellare xoa stergere";
    public const string EraseSigns = "删除 刪除 移除 卸载 卸載 解除安裝 削除 アンインストール 삭제 제거 حذف إزالة διαγραφ απεγκατ מחק מחיקה हटा";

    public const string RiskWords = "beli sil compre wis repor koop ode odemek";

    // Служебные слова, частые команды и пункты меню. Совпадение целого слова.
    public const string ForeignWords = @"
        datei bearbeiten ansicht hilfe und oder das der die zum mit aus ein eine nicht auf alle anzeigen drucken speichern offnen schliessen suchen weiter zuruck abbrechen anmelden zulassen einstellungen einloggen kopieren einfugen zurucksetzen erlauben fortsetzen erstellen wahlen unter jetzt neu fertig ja nein
        archivo editar ver ayuda de los las para por con una nuevo nueva abrir guardar cerrar siguiente volver buscar atras aceptar cancelar permitir iniciar confirmar salir imprimir opciones ajustes entrar cambiar seleccionar mostrar todos todas anterior descargar regresar vista herramientas continuar mas
        fichier affichage aide le la les des du avec pour sur tout nouveau nouvelle ouvrir enregistrer fermer suivant retour precedent rechercher valider annuler autoriser connexion continuer afficher imprimer quitter parametres outils permettre modifier ajouter accepter refuser choisir telecharger sans dans une
        modifica visualizza aiuto il gli della nella tutti apri salva chiudi avanti indietro cerca consenti accedi conferma annulla esci stampa impostazioni mostra aggiungi scegli scarica continua accetta nuovo nuova
        arquivo ajuda exibir uma nao salvar fechar seguinte voltar pesquisar procurar avancar sair aceitar configuracoes adicionar ferramentas
        plik edycja widok pomoc oraz dla nowy otworz zapisz zamknij dalej wstecz szukaj anuluj zezwol zaloguj pokaz ustawienia drukuj cofnij zezwalaj akceptuj
        dosya duzenle gorunum yardim ve veya icin yeni kaydet kapat ileri geri ara iptal izin ayarlar devam dosyalar kabul vazgec tamam yazdir
        bestand bewerken beeld het een van voor naar met nieuw openen opslaan sluiten volgende terug zoeken annuleren instellingen afdrukken doorgaan toestaan bevestigen inloggen opties
        редагування вигляд довидка допомога зберегти пошук закрити показати створити дозволити скасувати друк налаштування ще або продовжити друкувати додати перегляд редагувати
        редактиране изглед помощ отвори запази затвори напред откажи търсене продължи записване отваряне затваряне търси създай изход към
        датотека приказ помоћ уреди претрага прикажи прихвати потврди настави сачувај одустани подешавања даље
        захаваць адкрыць закрыць далей даведка выгляд
        soubor souboru upravy zobrazeni napoveda zpet dale dalsi hledat zrusit ulozit zavrit otevrit nastaveni subor spat hladat
        fisier editare vizualizare ajutor deschide salveaza inchide inainte inapoi cauta pentru
        fajl szerkesztes nezet sugo megnyitas mentes bezaras tovabb vissza kereses megsem
        arkiv redigera rediger hjelp visa visas och att spara oppna stang nasta tillbaka sok avbryt installningar bort
        filer gem luk abn til og forrige tilbage annuller indstillinger lagre lukk neste tilbake innstillinger
        tiedosto muokkaa nayta ohje avaa tallenna sulje seuraava takaisin etsi peruuta asetukset";

    // Тройки из локальных каталогов gettext, редкие в английских и русских
    // сообщениях. Учитываем только два совпадения в одном слове.
    public const string Trigrams = @"
        zei tei auf feh ehl rze ebe erz eil chl enn tze pei etz utz eis akt usg sch ung
        teu ouv tiq uve eux uet liq dui ieu oqu aqu rqu arq uvr eur
        ido dad nad mie zad ivo iad aza cue eja asa adu pia gad zan loq pue lha alh onh duz ilh nho
        zio zza zia nza raz iun avv cch ovr naz caz uzi uov vvi chi gli
        aan lij voe naa gev ijd ijk aam aal tij raa rij waa kke voo geg wij oeg oor
        yor lir iyo ekl aya anm uru diz enm iml miy ikl mek kte rak prz ych kow czn owy rzy dzi czy cze icz acj
        ють юва тув ною кув ньо вих льо вув одж ьов кою ява вър ващ изп пъл изт ълн чва олз лзв зпо дър дъл ърж
        врш ште држ ишт тач шав авр ньн чэн энн цца ныя ызн адз ьня шча ачэ ецц ацы
        uje kov zov zka roz eaz tul rii lul sze cso ssz szt sza hoz dsz kez taa kki rkk iin yck ska skr avn sjo asj";

    public const string Endings = @"ieren ichen ucken ungen enden stellen alten chen eren ijken ingen atie zione zioni izzare isci iendo ando ados adas cion ciones izar ecer iciar oyer iser icher irmer iquer registrer aj uj owac nie mek mak lari leri ити вати увати ання ення ване иране иць ыць аць еце ај";
}
