namespace Tropo.Terminal;

static class CaptionData
{
    // Только целая подпись. Опасное продолжение снова включает все запреты.
    public const string Ordinary = @"
        (?:все |непрочитанные |показать |папка |почта )?входящие(?: письма| сообщения| вызовы| документы| запросы| звонки| уведомления| файлы| заявки| факсы| данные| приглашения)?(?: *\(\d+\))?|папка входящих|
        (?:аудио|видео|линейный |микрофонный )вход|вход (?:микрофона|hdmi|аудио)|уровень входа|входн(?:ой|ое|ые) (?:сигнал|данные|уровень|звук|устройство|файл|поток|формат)|
        (?:показать |авто|машинный )?перевод(?:чик| (?:текста|страницы|документа|строки|субтитров|слова|выделенного|выделенного текста|предложения|интерфейса|сообщения|сайта))|язык перевода|автоперевод|машинный перевод|
        перевести (?:страницу|текст|документ|слово|фразу|выделенн(?:ое|ый текст)|сайт|субтитры|в (?:верхний|нижний) регистр)|
        (?:перевести|перевод)(?: текст| страницу| документ)? (?:на|с) (?:(?:русск|английск|немецк|французск|итальянск|японск|испанск|польск|чешск|украинск|португальск|китайск|арабск|турецк|корейск)(?:ий|ого)|другой|другого)(?: язык[а]?)?|
        отправить (?:(?:файл |папку |выделенное |файлы |документ )?в (?:zip-)?архив|на задний план|назад)|отправленные(?: письма| сообщения)?|(?:по |показать |адрес |имя )?отправител[ьяю]|
        (?:числовой|буквенный|денежный|общий|текстовый|процентный|дробный|научный|краткий|длинный|копировать|изменить) формат|
        формат (?:по образцу|числа|чисел|даты|времени|файла|видео|аудио|изображения|бумаги|вывода|данных|записи|рисунка|фигуры)|
        формат(?:ирование)? (?:ячеек|ячейки|текста|абзаца|страницы|шрифта|символов|кода|таблицы|документа|диаграммы)|
        форматировать (?:код|выделение|текст|ячейки|ячейку|абзац|таблицу|документ|страницу)|панель форматирования|(?:условное|вставить|копировать|очистить|показать) форматирование|
        (?:(?:дополнительная |подробная |системная |показать )?информация(?: о (?:файле|системе|программе|документе|версии|приложении|компьютере|странице|подключении|папке|диске|проекте))?|информационн(?:ая панель|ое окно)|трансформаци[ия]|трансформировать)|
        разрешение (?:экрана|дисплея|печати|видео|изображения|фото)|(?:высокое|низкое|изменить) разрешение|разреш[её]нные угрозы|
        (?:недавно )?удал[её]нные(?: письма| элементы| файлы| сообщения)?|папка удал[её]нных|
        сброс(?:ить)? (?:масштаб[а]?|фильтр[аы]?|вид[а]?|поворот[а]?|цвет[а]?|выделени[ея]|сортировк[уи]|панорамировани[ея]|приближение)|
        очистить (?:(?:поле |строку )поиска|поиск|фильтры?|выделение|форматирование)|найти и заменить|поиск и замена|автозамена|параметры автозамены|
        (?:цветовое )?оформление(?: страницы| текста| окна| слайда| диаграммы| интерфейса)?|(?:тема|настройки|варианты|цвет) оформления|
        установить (?:масштаб|шрифт(?: по умолчанию)?|отступ|закладку|маркер|флажок|цвет|ширину|высоту|курсор|фон)|предустановки|предустановленные стили|
        (?:выйти из|войти в) (?:полноэкранн(?:ого|ый) режим[а]?|режим[а]? (?:чтения|просмотра|редактирования))|вывести на (?:экран|печать)|
        перезапустить (?:игру|уровень|раунд|видео|ролик|песню|трек|воспроизведение|таймер)|restart (?:the )?(?:game|level|round|video|song|track|playback|timer)|
        истори[яи] (?:входов|входа)|журнал входов|(?:login|sign ?in|log ?in) (?:history|activity)|
        ключевые слова|добавить ключевое слово|по ключевым словам|
        (?-i:Pin|pin)|pin (?:(?:this )?(?:tab|page|window|pane|folder|item|file|chat|message|app|extension|conversation)|to (?:the )?(?:taskbar|start|start menu|quick access|top|toolbar|sidebar))|
        (?:toggle |insert )?subscript(?:s| text| and superscript| style| size| position| offset)?|
        (?:(?:page|bottom|top|left|right|no|outside|inside|all|table|outer|inner|horizontal|vertical|thick|thin|double) )?border(?:s|less| color| width| style)?|
        (?:sort|ascending|descending|reverse|selection|tab|layer|reading|display|alphabetical) order|reorder (?:tabs|pages|columns|rows|items)|order by (?:name|date|size|type)|(?:un)?ordered list|
        (?:sound |voice |screen |audio |video )?recorder|
        (?:number|letter|cell|date|time|file|image|video|audio|output|currency|text|paragraph|font|page|paper|picture|custom) format|
        format (?:cells?|text|page|paragraph|painter|code|selection|table|document|chart|shape|axis|background|numbers?|date|time|picture|font|column|row)|
        (?:conditional |copy |paste |text |show |hide )?formatting(?: marks)?|autoformat|transformations?|
        (?:(?:file|system|more|document|codec|about|show|app|page|additional|detailed|general|network|connection|device|version|personal|product|media|account|contact|image|help|project|folder) )?information(?: panel| bar| about updates)?|
        reset (?:zoom|view|rotation|filters?|layout|position|colou?rs?|scale|angle|orientation|pan)|(?:audio |color |brush |equalizer |style |video |export |view |print )?presets?(?: manager)?|
        clear (?:search|search box|filters?|selection|formatting|highlight)|send (?:to back|backwards?|(?:file |folder )?to archive)|(?:sort by |show )?sender(?: address| name)?|
        key (?:bindings|mapping|signature|frames?|shortcuts)|insert key frame|(?:shortcut|function|enter|shift|ctrl|alt) key|
        block (?:quote|selection|indent)|(?:code|insert|select) block|(?:find|search) and replace|replace (?:dialog|tab)|
        run (?:time|slideshow|slide show|spell check|animation|preview)|call (?:history|log|duration|stack|settings)|shared (?:media|files|folders?)|allowed threats";
}
