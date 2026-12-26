"""Structured command translations. Preserve user text after the action phrase."""

import re
import unicodedata
from urllib.parse import urlsplit

LANGUAGES = {
    "auto": "Auto-detect",
    "en": "English",
    "hi": "हिन्दी · Hindi",
    "ta": "தமிழ் · Tamil",
    "bn": "বাংলা · Bengali",
    "ur": "اردو · Urdu",
    "id": "Bahasa Indonesia",
    "fa": "فارسی · Persian",
    "ru": "Русский · Russian",
    "te": "తెలుగు · Telugu",
    "es": "Español",
    "fr": "Français",
    "de": "Deutsch",
    "it": "Italiano",
    "pt": "Português",
    "zh": "中文",
    "ja": "日本語",
    "ko": "한국어",
    "ar": "العربية",
    "nl": "Nederlands",
    "tr": "Türkçe",
    "pl": "Polski",
    "sv": "Svenska",
    "th": "ไทย",
    "vi": "Tiếng Việt",
    "mr": "मराठी",
    "gu": "ગુજરાતી",
    "kn": "ಕನ್ನಡ",
    "ml": "മലയാളം",
}

_ACTIONS = {
    "show menu": "मेनू दिखाओ|मेन्यू दिखाओ|மெனுவைக் காட்டு|মেনু দেখাও|مینو دکھاؤ|tampilkan menu|buka menu|منو را نشان بده|покажи меню|меню|మెనూ చూపించు",
    "open settings": "सेटिंग्स खोलो|सेटिंग खोलो|அமைப்புகளைத் திற|সেটিংস খোলো|سیٹنگز کھولو|buka pengaturan|تنظیمات را باز کن|открой настройки|సెట్టింగ్స్ తెరువు",
    "show my list": "मेरी सूची दिखाओ|मेरी लिस्ट दिखाओ|என் பட்டியலைக் காட்டு|আমার তালিকা দেখাও|میری فہرست دکھاؤ|tampilkan daftar saya|لیست من را نشان بده|покажи мой список|నా జాబితా చూపించు",
    "play music": "गाना चलाओ|संगीत चलाओ|பாடலை இயக்கு|গান চালাও|گانا چلاؤ|putar musik|موسیقی پخش کن|включи музыку|పాట పెట్టు",
    "pause the music": "गाना रोको|பாடலை நிறுத்து|গান থামাও|گانا روکو|jeda musik|موسیقی را متوقف کن|поставь музыку на паузу|పాట ఆపు",
    "stop timer": "टाइमर बंद करो|टाइमर रोको|டைமரை நிறுத்து|টাইমার বন্ধ করো|ٹائمر بند کرو|hentikan timer|تایمر را متوقف کن|останови таймер|టైమర్ ఆపు",
    "volume up": "आवाज़ बढ़ाओ|आवाज बढ़ाओ|ஒலியை அதிகரி|আওয়াজ বাড়াও|آواز بڑھاؤ|naikkan volume|صدا را زیاد کن|прибавь громкость|వాల్యూమ్ పెంచు",
    "volume down": "आवाज़ कम करो|आवाज कम करो|ஒலியைக் குறை|আওয়াজ কমাও|آواز کم کرو|turunkan volume|صدا را کم کن|убавь громкость|వాల్యూమ్ తగ్గించు",
    "explain this": "इसे समझाओ|இதை விளக்கு|এটা বোঝাও|یہ سمجھاؤ|jelaskan ini|این را توضیح بده|объясни это|ఇది వివరించు",
    "show weather": "मौसम बताओ|வானிலை காட்டு|আবহাওয়া দেখাও|موسم بتاؤ|tampilkan cuaca|هوا چطوره|покажи погоду|వాతావరణం చెప్పు",
    "stop listening": "सुनना बंद करो|கேட்பதை நிறுத்து|শোনা বন্ধ করো|سننا بند کرو|berhenti mendengarkan|گوش نده|перестань слушать|వినడం ఆపు",
}
for _key, _translations in {
    "show menu": "menü anzeigen|zeige das menü|affiche le menu|montre le menu|muestra el menú|mostrar menú|mostre o menu|mostra il menu",
    "open settings": "öffne die einstellungen|einstellungen öffnen|ouvre les paramètres|abre la configuración|abre los ajustes|abra as configurações|apri le impostazioni",
    "show my list": "zeige meine liste|montre ma liste|muestra mi lista|mostre minha lista|mostra la mia lista",
    "play music": "spiele musik|joue de la musique|reproduce música|toca música|toque música|riproduci musica",
    "pause the music": "musik pausieren|mets la musique en pause|pausa la música|pause a música|metti in pausa la musica",
    "stop timer": "stoppe den timer|timer stoppen|arrête le minuteur|para el temporizador|pare o temporizador|ferma il timer",
    "volume up": "lauter|monte le volume|sube el volumen|aumente o volume|alza il volume",
    "volume down": "leiser|baisse le volume|baja el volumen|diminua o volume|abbassa il volume",
    "explain this": "erkläre das|explique ça|explica esto|explique isso|spiega questo",
    "show weather": "wie ist das wetter|quel temps fait-il|qué tiempo hace|como está o tempo|che tempo fa",
    "stop listening": "hör auf zuzuhören|arrête d'écouter|deja de escuchar|pare de ouvir|smetti di ascoltare",
}.items():
    _ACTIONS[_key] += "|" + _translations
EXACT = {alias: command for command, aliases in _ACTIONS.items() for alias in aliases.split("|")}
UNITS = {
    "minutes": "minute|minuten|minutes|minuto|minutos|minuti|मिनट|நிமிடம்|நிமிடங்கள்|நிமிட|মিনিট|منٹ|menit|دقیقه|минуту|минут|минуты|నిమిషాలు|నిమిషాల",
    "seconds": "sekunde|sekunden|seconde|secondes|segundo|segundos|secondo|secondi|सेकंड|सेकेंड|வினாடி|வினாடிகள்|সেকেন্ড|سیکنڈ|detik|ثانیه|секунду|секунды|секунд|సెకన్లు",
    "hours": "stunde|stunden|heure|heures|hora|horas|ora|ore|घंटे|घंटा|மணி|ঘণ্টা|گھنٹے|jam|ساعت|час|часа|часов|గంటలు",
}
NUMBERS = {
    n: i
    for words in (
        "eins zwei drei vier fünf sechs sieben acht neun zehn",
        "un deux trois quatre cinq six sept huit neuf dix",
        "uno dos tres cuatro cinco seis siete ocho nueve diez",
        "um dois três quatro cinco seis sete oito nove dez",
        "uno due tre quattro cinque sei sette otto nove dieci",
        "एक दो तीन चार पाँच छह सात आठ नौ दस",
        "ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது பத்து",
        "এক দুই তিন চার পাঁচ ছয় সাত আট নয় দশ",
        "ایک دو تین چار پانچ چھ سات آٹھ نو دس",
        "satu dua tiga empat lima enam tujuh delapan sembilan sepuluh",
        "یک دو سه چهار پنج شش هفت هشت نه ده",
        "один два три четыре пять шесть семь восемь девять десять",
        "ఒక రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది",
    )
    for i, n in enumerate(words.split(), 1)
}
NUMBERS.update({"पांच": 5, "одну": 1, "две": 2, "пятнадцать": 15, "тридцать": 30, "पंद्रह": 15})
NUMBERS.update(
    {
        "eine": 1,
        "einen": 1,
        "une": 1,
        "una": 1,
        "uma": 1,
        "duas": 2,
        "quinze": 15,
        "fünfzehn": 15,
        "quince": 15,
        "quindici": 15,
    }
)
APPS = {
    "rechner": "Calculator",
    "taschenrechner": "Calculator",
    "calculatrice": "Calculator",
    "calculadora": "Calculator",
    "calcolatrice": "Calculator",
    "bloc-notes": "Notepad",
    "bloc de notas": "Notepad",
    "bloco de notas": "Notepad",
    "blocco note": "Notepad",
    "कैलकुलेटर": "Calculator",
    "कैलकुलेटर ऐप": "Calculator",
    "калькулятор": "Calculator",
    "kalkulator": "Calculator",
    "ক্যালকুলেটর": "Calculator",
    "கால்குலேட்டர்": "Calculator",
    "کیلکولیٹر": "Calculator",
    "ماشین حساب": "Calculator",
    "క్యాలిక్యులేటర్": "Calculator",
    "नोटपैड": "Notepad",
    "блокнот": "Notepad",
    "क्रोम": "Chrome",
}


def local_command(text):
    stripped = text.strip().rstrip("।.?!۔")
    key = stripped.casefold().lstrip("¿¡")
    if key in EXACT:
        return EXACT[key]
    if re.match(
        r"^(?:agent|plan a job|note|todo|task|remind me|write|type|open|search|draft|find|make a|take a|set (?:a )?timer|start (?:a )?timer|timer \d+\s+(?:hours?|minutes?|seconds?))\b",
        key,
    ):
        return text
    if re.search(r"टाइमर|டைமர்|টাইমার|ٹائمر|timer|minuteur|temporizador|تایمر|таймер|టైమర్", key):
        # French and English share "minute". A literal English "timer"
        # inside another command must not consume the whole request.
        if "minuteur" not in key and re.search(r"\bminutes?\b", key):
            return text
        for unit, words in UNITS.items():
            match = re.search(r"(\S+)\s+(?:" + words + r")(?:\s|$)", key)
            if match:
                raw = match[1]
                count = NUMBERS.get(raw)
                if raw.isdecimal() and len(raw) < 6:
                    count = int(raw)
                if count:
                    return f"timer {count} {unit}"
    m = re.fullmatch(
        r"(.+?)(?: को)? (?:खोलो|खोलें|खोल दो|திற|திறக்கவும்|খোলো|کھولو|را باز کن|తెరువు)", stripped, re.I
    )
    m = m or re.fullmatch(
        r"(?:buka|открой|запусти|öffne|abri[r]?|abre|abra|apri|ouvre) (?:(?:den|die|das|le|la|el|a|o|il) )?(.+)",
        stripped,
        re.I,
    )
    if m:
        return "open " + APPS.get(m[1].casefold(), m[1])
    if m := re.fullmatch(
        r"(?:ajoute|añade|agrega|adicione|aggiungi|setze) (.+?) (?:à ma liste|a mi lista|à minha lista|alla mia lista|auf meine liste)",
        stripped,
        re.I,
    ):
        return "todo: " + m[1]
    for kind, prefix in (
        (
            "note: ",
            "notiere|prends une note|note que|toma nota|anota|anote|prendi nota|नोट लिखो|नोट बनाओ|குறிப்பு எழுது|নোট লেখো|نوٹ لکھو|catat|buat catatan|یادداشت کن|запиши|создай заметку|నోట్ రాయి",
        ),
        (
            "todo: ",
            "auf meine liste|ajoute à ma liste|añade a mi lista|adicione à lista|aggiungi alla lista|सूची में जोड़ो|பட்டியலில் சேர்|তালিকায় যোগ করো|فہرست میں شامل کرو|tambahkan ke daftar|به لیست اضافه کن|добавь в список|జాబితాకు జోడించు",
        ),
    ):
        if m := re.fullmatch("(?:" + prefix + r")[ ,:]+(.+)", stripped, re.I):
            return kind + m[1]
    return text


def named_sites(raw):
    result = {}
    for row in raw.splitlines():
        if not row.strip():
            continue
        name, _, link = row.partition("=")
        name = name.strip().casefold()
        link = link.strip()
        parsed = urlsplit(link)
        if (
            not name
            or not parsed.hostname
            or parsed.scheme != "https"
            or parsed.username is not None
            or any(c.isspace() or unicodedata.category(c).startswith("C") for c in link)
            or "\\" in link
        ):
            raise ValueError(
                "Use a name and an HTTPS address for each site, like calendar=https://calendar.google.com."
            )
        if name in result:
            raise ValueError("Give each site a different name.")
        result[name] = link
    return result
