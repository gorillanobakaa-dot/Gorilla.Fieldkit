# -*- coding: utf-8 -*-
"""The words the cleaner says, in several languages. Picked from the computer's language;
--lang en|ro|es|it|fr|de|pt chooses one. To add a language, copy the "en" block and translate it."""

import locale
import os

TEXT = {
    "en": dict(
        found="Found {n} AI tools on this computer: {p} installed, {l} only left traces behind.",
        close="Close every AI app first (Claude, Codex, Cursor, Antigravity ...). A running app is skipped.",
        ask="What do you want to do?",
        m1="Quick tidy-up", d1="caches and logs only, nothing you would miss",
        m2="Clean slate", d2="start fresh before recording new lessons: old chats, tool output,\n"
           "                                temp scripts, scratch and caches of EVERY AI tool.\n"
           "                                Kept: programs, settings, logins, skills, memory, git projects",
        m3="Remove leftovers", d3="everything left by AI tools you already uninstalled",
        m4="Uninstall AI tools", d4="you choose which ones: each is uninstalled and every trace goes",
        m5="Package junk", d5="unused packages and download caches of ALL programs",
        m6="Downloaded models", d6="AI model files (often tens of GB)",
        m7="Step by step", d7="the detailed levels 1-5",
        tools="{n} installed",
        pick="Type a number and press Enter (just Enter = stop): ",
        nothing="Nothing done.",
        preview="The full list is here: {f}",
        would="This would free about {b} from {n} places.",
        only_preview="Preview only - nothing was moved.",
        yes="Type YES to move them to the {bin}: ",
        yeswords="YES",
        done="DONE. {b} moved to the {bin} ({n} places). {s} skipped (in use or protected).",
        undo="Changed your mind? Everything is in the {bin}: restore it from there.",
        empty="The space is freed for good when you empty the {bin}.",
        scripts="Copy of every script and note found in what moved: {f}",
        log="Log: {f}",
        after="Next: start the new lesson with  fk capture start --project NAME --lesson WHY",
        rbin="Recycle Bin", trash="Trash",
        mapping="Looking at every AI tool on this computer (about a minute) ...",
        binfull='This is {b}, but the {bin} has room for only {r} (its limit is {m}). When it is full, Windows PERMANENTLY deletes the oldest things in it to make room. First empty what you no longer need from the {bin}, raise its size (right-click it, Properties), or clean in parts with --only.',
        again='Please type a number from {a} to {b}.',
        stopped='Stopped. Nothing was moved after this point; the log says what was.',
        bytool='What would go, tool by tool, every place with its full path (biggest first):',
        inuse='In use right now (touched within {age}): listed and measured, NOT moved:',
        places='in {n} places',
        running='Running now: {x}. They are included; what they touched lately stays{b}.',
        head='Everything goes to the {bin}; nothing is deleted for good.',
        admin='Admin rights: {a}.   Cleaning for: {home}',
        y='yes',
        n='no',
        mapped='Map ready in {s} s: {i} AI tools installed, {l} with leftovers. Details: {f}',
        checked='... {n} places checked',
        enter='Press Enter to close this window.',
        checking="Checking each place before choosing it (git projects, logins, open files) ...",
    ),
    "ro": dict(
        found="Am găsit {n} programe AI pe acest calculator: {p} instalate, {l} doar au lăsat urme.",
        close="Închide mai întâi toate aplicațiile AI (Claude, Codex, Cursor, Antigravity ...). Una pornită e sărită.",
        ask="Ce vrei să faci?",
        m1="Curățenie rapidă", d1="doar cache și jurnale, nimic care să-ți lipsească",
        m2="Start curat", d2="pornești de la zero înainte de lecții noi: conversații vechi, rezultate de\n"
           "                                unelte, scripturi temporare, ciorne și cache de la TOATE programele AI.\n"
           "                                Rămân: programe, setări, conturi, skill-uri, memorie, proiecte git",
        m3="Resturi", d3="tot ce au lăsat programele AI pe care le-ai dezinstalat deja",
        m4="Dezinstalează AI", d4="alegi tu care: fiecare e dezinstalat și dispare orice urmă",
        m5="Pachete inutile", d5="pachete nefolosite și cache de descărcări ale TUTUROR programelor",
        m6="Modele descărcate", d6="fișiere de modele AI (deseori zeci de GB)",
        m7="Pas cu pas", d7="nivelurile detaliate 1-5",
        tools="{n} instalate",
        pick="Scrie un număr și apasă Enter (doar Enter = stop): ",
        nothing="Nu am făcut nimic.",
        preview="Lista completă e aici: {f}",
        would="Asta ar elibera cam {b} din {n} locuri.",
        only_preview="Doar previzualizare - nu am mutat nimic.",
        yes="Scrie DA ca să le mut în {bin}: ",
        yeswords="DA YES",
        done="GATA. Am mutat {b} în {bin} ({n} locuri). {s} sărite (folosite sau protejate).",
        undo="Te-ai răzgândit? Totul e în {bin}: restaurează de acolo.",
        empty="Spațiul se eliberează definitiv când golești {bin}.",
        scripts="Copie a tuturor scripturilor și notițelor din ce s-a mutat: {f}",
        log="Jurnal: {f}",
        after="Apoi: pornește lecția nouă cu  fk capture start --project NUME --lesson MOTIV",
        rbin="Coșul de gunoi", trash="Coșul de gunoi",
        mapping="Mă uit la fiecare program AI de pe calculator (cam un minut) ...",
        binfull='Sunt {b}, dar în {bin} mai încap doar {r} (limita e {m}). Când e plin, Windows șterge DEFINITIV cele mai vechi lucruri din el ca să facă loc. Golește întâi din {bin} ce nu-ți mai trebuie, mărește-i limita (clic dreapta, Proprietăți) sau curăță pe bucăți cu --only.',
        again='Scrie un număr de la {a} la {b}.',
        stopped='Oprit. După acest punct nu s-a mutat nimic; jurnalul spune ce s-a mutat.',
        bytool='Ce ar pleca, program cu program, fiecare loc cu calea completă (cele mai mari întâi):',
        inuse='Folosite chiar acum (atinse în ultimele {age}): listate și măsurate, NU mutate:',
        places='în {n} locuri',
        running='Pornite acum: {x}. Sunt incluse; ce au atins de curând rămâne{b}.',
        head='Totul ajunge în {bin}; nimic nu se șterge definitiv.',
        admin='Drepturi de administrator: {a}.   Curăț pentru: {home}',
        y='da',
        n='nu',
        mapped='Harta e gata în {s} s: {i} programe AI instalate, {l} cu urme. Detalii: {f}',
        checked='... {n} locuri verificate',
        enter='Apasă Enter ca să închizi fereastra.',
        checking="Verific fiecare loc înainte să-l aleg (proiecte git, conturi, fișiere deschise) ...",
    ),
    "es": dict(
        found="Encontré {n} herramientas de IA: {p} instaladas, {l} solo dejaron restos.",
        close="Cierra primero todas las apps de IA (Claude, Codex, Cursor, Antigravity ...). Una abierta se salta.",
        ask="¿Qué quieres hacer?",
        m1="Limpieza rápida", d1="solo cachés y registros, nada que vayas a echar de menos",
        m2="Empezar de cero", d2="antes de grabar lecciones nuevas: chats viejos, resultados de herramientas,\n"
           "                                scripts temporales, borradores y cachés de TODAS las IA.\n"
           "                                Se conservan: programas, ajustes, cuentas, skills, memoria, proyectos git",
        m3="Restos", d3="todo lo que dejaron las IA que ya desinstalaste",
        m4="Desinstalar IA", d4="tú eliges cuáles: se desinstalan y no queda ningún rastro",
        m5="Paquetes inútiles", d5="paquetes sin uso y cachés de descarga de TODOS los programas",
        m6="Modelos descargados", d6="archivos de modelos de IA (a menudo decenas de GB)",
        m7="Paso a paso", d7="los niveles detallados 1-5",
        tools="{n} instaladas",
        pick="Escribe un número y pulsa Enter (solo Enter = parar): ",
        nothing="No hice nada.",
        preview="La lista completa está aquí: {f}",
        would="Esto liberaría unos {b} de {n} lugares.",
        only_preview="Solo vista previa - no se movió nada.",
        yes="Escribe SI para moverlos a la {bin}: ",
        yeswords="SI SÍ YES",
        done="LISTO. {b} movidos a la {bin} ({n} lugares). {s} saltados (en uso o protegidos).",
        undo="¿Cambiaste de idea? Todo está en la {bin}: restáuralo desde allí.",
        empty="El espacio se libera del todo al vaciar la {bin}.",
        scripts="Copia de cada script y nota encontrada en lo movido: {f}",
        log="Registro: {f}",
        after="Después: empieza la lección nueva con  fk capture start --project NOMBRE --lesson MOTIVO",
        rbin="Papelera de reciclaje", trash="Papelera",
        mapping="Revisando cada herramienta de IA del equipo (un minuto) ...",
        binfull='Son {b}, pero en la {bin} solo caben {r} (su límite es {m}). Cuando se llena, Windows borra PARA SIEMPRE lo más antiguo que contiene. Vacía primero lo que ya no necesites, aumenta su tamaño (clic derecho, Propiedades) o limpia por partes con --only.',
        again='Escribe un número del {a} al {b}.',
        stopped='Detenido. No se movió nada más; el registro dice lo que se movió.',
        bytool='Lo que se iría, herramienta por herramienta, cada lugar con su ruta completa (lo más grande primero):',
        inuse='En uso ahora mismo (tocado en las últimas {age}): listado y medido, NO movido:',
        places='en {n} lugares',
        running='Abiertas ahora: {x}. Se incluyen; lo que tocaron hace poco se queda{b}.',
        head='Todo va a la {bin}; nada se borra para siempre.',
        admin='Permisos de administrador: {a}.   Limpiando para: {home}',
        y='sí',
        n='no',
        mapped='Mapa listo en {s} s: {i} herramientas de IA instaladas, {l} con restos. Detalles: {f}',
        checked='... {n} lugares revisados',
        enter='Pulsa Enter para cerrar esta ventana.',
        checking="Compruebo cada lugar antes de elegirlo (proyectos git, cuentas, archivos abiertos) ...",
    ),
    "it": dict(
        found="Ho trovato {n} strumenti IA: {p} installati, {l} hanno solo lasciato tracce.",
        close="Chiudi prima tutte le app IA (Claude, Codex, Cursor, Antigravity ...). Una aperta viene saltata.",
        ask="Cosa vuoi fare?",
        m1="Pulizia rapida", d1="solo cache e log, niente che ti mancherà",
        m2="Ripartire da zero", d2="prima di registrare nuove lezioni: vecchie chat, output degli strumenti,\n"
           "                                script temporanei, bozze e cache di TUTTE le IA.\n"
           "                                Restano: programmi, impostazioni, account, skill, memoria, progetti git",
        m3="Avanzi", d3="tutto ciò che hanno lasciato le IA già disinstallate",
        m4="Disinstalla IA", d4="scegli tu quali: vengono disinstallate e sparisce ogni traccia",
        m5="Pacchetti inutili", d5="pacchetti inutilizzati e cache di download di TUTTI i programmi",
        m6="Modelli scaricati", d6="file di modelli IA (spesso decine di GB)",
        m7="Passo per passo", d7="i livelli dettagliati 1-5",
        tools="{n} installati",
        pick="Scrivi un numero e premi Invio (solo Invio = stop): ",
        nothing="Non ho fatto niente.",
        preview="L'elenco completo è qui: {f}",
        would="Libererebbe circa {b} da {n} posti.",
        only_preview="Solo anteprima - non ho spostato niente.",
        yes="Scrivi SI per spostarli nel {bin}: ",
        yeswords="SI SÌ YES",
        done="FATTO. {b} spostati nel {bin} ({n} posti). {s} saltati (in uso o protetti).",
        undo="Hai cambiato idea? È tutto nel {bin}: ripristina da lì.",
        empty="Lo spazio si libera del tutto quando svuoti il {bin}.",
        scripts="Copia di ogni script e nota trovata in ciò che è stato spostato: {f}",
        log="Registro: {f}",
        after="Poi: inizia la nuova lezione con  fk capture start --project NOME --lesson MOTIVO",
        rbin="Cestino", trash="Cestino",
        mapping="Controllo ogni strumento IA del computer (circa un minuto) ...",
        binfull="Sono {b}, ma nel {bin} c'è posto solo per {r} (il limite è {m}). Quando è pieno, Windows cancella PER SEMPRE le cose più vecchie al suo interno. Svuota prima ciò che non ti serve, aumentane la dimensione (clic destro, Proprietà) o pulisci a parti con --only.",
        again='Scrivi un numero da {a} a {b}.',
        stopped='Fermato. Non è stato spostato altro; il registro dice cosa è stato spostato.',
        bytool='Cosa andrebbe via, strumento per strumento, ogni posto con il percorso completo (prima i più grandi):',
        inuse='In uso adesso (toccato nelle ultime {age}): elencato e misurato, NON spostato:',
        places='in {n} posti',
        running='Aperti ora: {x}. Sono inclusi; ciò che hanno toccato di recente resta{b}.',
        head='Tutto va nel {bin}; niente viene cancellato per sempre.',
        admin='Diritti di amministratore: {a}.   Pulisco per: {home}',
        y='sì',
        n='no',
        mapped='Mappa pronta in {s} s: {i} strumenti IA installati, {l} con resti. Dettagli: {f}',
        checked='... {n} posti controllati',
        enter='Premi Invio per chiudere questa finestra.',
        checking="Controllo ogni posto prima di sceglierlo (progetti git, account, file aperti) ...",
    ),
    "fr": dict(
        found="J'ai trouvé {n} outils d'IA : {p} installés, {l} ont seulement laissé des traces.",
        close="Fermez d'abord toutes les applis d'IA (Claude, Codex, Cursor, Antigravity ...). Une appli ouverte est sautée.",
        ask="Que voulez-vous faire ?",
        m1="Ménage rapide", d1="seulement caches et journaux, rien qui vous manquera",
        m2="Repartir à zéro", d2="avant d'enregistrer de nouvelles leçons : vieilles discussions, sorties d'outils,\n"
           "                                scripts temporaires, brouillons et caches de TOUTES les IA.\n"
           "                                Gardés : programmes, réglages, comptes, skills, mémoire, projets git",
        m3="Restes", d3="tout ce que les IA déjà désinstallées ont laissé",
        m4="Désinstaller des IA", d4="vous choisissez : désinstallées et plus aucune trace",
        m5="Paquets inutiles", d5="paquets inutilisés et caches de téléchargement de TOUS les programmes",
        m6="Modèles téléchargés", d6="fichiers de modèles d'IA (souvent des dizaines de Go)",
        m7="Pas à pas", d7="les niveaux détaillés 1-5",
        tools="{n} installés",
        pick="Tapez un numéro puis Entrée (Entrée seule = arrêter) : ",
        nothing="Rien n'a été fait.",
        preview="La liste complète est ici : {f}",
        would="Cela libérerait environ {b} depuis {n} endroits.",
        only_preview="Aperçu seulement - rien n'a été déplacé.",
        yes="Tapez OUI pour les mettre dans la {bin} : ",
        yeswords="OUI YES",
        done="TERMINÉ. {b} mis dans la {bin} ({n} endroits). {s} sautés (utilisés ou protégés).",
        undo="Changé d'avis ? Tout est dans la {bin} : restaurez depuis là.",
        empty="La place est vraiment libérée quand vous videz la {bin}.",
        scripts="Copie de chaque script et note trouvés dans ce qui a été déplacé : {f}",
        log="Journal : {f}",
        after="Ensuite : commencez la nouvelle leçon avec  fk capture start --project NOM --lesson RAISON",
        rbin="Corbeille", trash="Corbeille",
        mapping="Je regarde chaque outil d'IA de l'ordinateur (environ une minute) ...",
        binfull="Cela fait {b}, mais la {bin} n'a de place que pour {r} (sa limite est {m}). Quand elle est pleine, Windows supprime DÉFINITIVEMENT ce qu'elle contient de plus ancien. Videz d'abord ce dont vous n'avez plus besoin, augmentez sa taille (clic droit, Propriétés) ou nettoyez par parties avec --only.",
        again='Tapez un nombre de {a} à {b}.',
        stopped="Arrêté. Rien d'autre n'a été déplacé ; le journal dit ce qui l'a été.",
        bytool="Ce qui partirait, outil par outil, chaque endroit avec son chemin complet (les plus gros d'abord) :",
        inuse="En cours d'utilisation (touché dans les dernières {age}) : listé et mesuré, PAS déplacé :",
        places='à {n} endroits',
        running="Ouverts maintenant : {x}. Ils sont inclus ; ce qu'ils ont touché récemment reste{b}.",
        head="Tout va dans la {bin} ; rien n'est supprimé pour de bon.",
        admin='Droits administrateur : {a}.   Nettoyage pour : {home}',
        y='oui',
        n='non',
        mapped="Carte prête en {s} s : {i} outils d'IA installés, {l} avec des restes. Détails : {f}",
        checked='... {n} endroits vérifiés',
        enter='Appuyez sur Entrée pour fermer cette fenêtre.',
        checking="Je vérifie chaque endroit avant de le choisir (projets git, comptes, fichiers ouverts) ...",
    ),
    "de": dict(
        found="{n} KI-Programme gefunden: {p} installiert, {l} haben nur Spuren hinterlassen.",
        close="Schließe zuerst alle KI-Apps (Claude, Codex, Cursor, Antigravity ...). Eine laufende App wird übersprungen.",
        ask="Was möchtest du tun?",
        m1="Schnell aufräumen", d1="nur Caches und Protokolle, nichts, was du vermisst",
        m2="Neu anfangen", d2="vor neuen Lektionen: alte Chats, Werkzeug-Ausgaben, temporäre Skripte,\n"
           "                                Entwürfe und Caches ALLER KI-Programme.\n"
           "                                Bleibt: Programme, Einstellungen, Konten, Skills, Gedächtnis, Git-Projekte",
        m3="Reste", d3="alles, was bereits deinstallierte KI-Programme hinterlassen haben",
        m4="KI deinstallieren", d4="du wählst: deinstalliert, jede Spur verschwindet",
        m5="Paket-Müll", d5="ungenutzte Pakete und Download-Caches ALLER Programme",
        m6="Geladene Modelle", d6="KI-Modelldateien (oft zig GB)",
        m7="Schritt für Schritt", d7="die genauen Stufen 1-5",
        tools="{n} installiert",
        pick="Zahl eingeben und Enter drücken (nur Enter = aufhören): ",
        nothing="Nichts getan.",
        preview="Die ganze Liste steht hier: {f}",
        would="Das würde etwa {b} an {n} Stellen frei machen.",
        only_preview="Nur Vorschau - nichts wurde verschoben.",
        yes="JA eingeben, um sie in den {bin} zu verschieben: ",
        yeswords="JA YES",
        done="FERTIG. {b} in den {bin} verschoben ({n} Stellen). {s} übersprungen (in Benutzung oder geschützt).",
        undo="Anders überlegt? Alles liegt im {bin}: von dort wiederherstellen.",
        empty="Der Platz ist erst frei, wenn du den {bin} leerst.",
        scripts="Kopie aller Skripte und Notizen aus dem Verschobenen: {f}",
        log="Protokoll: {f}",
        after="Danach: neue Lektion starten mit  fk capture start --project NAME --lesson GRUND",
        rbin="Papierkorb", trash="Papierkorb",
        mapping="Ich sehe mir jedes KI-Programm an (etwa eine Minute) ...",
        binfull='Das sind {b}, aber im {bin} ist nur Platz für {r} (Grenze: {m}). Ist er voll, löscht Windows das Älteste darin ENDGÜLTIG. Leere zuerst, was du nicht mehr brauchst, vergrößere ihn (Rechtsklick, Eigenschaften) oder bereinige in Teilen mit --only.',
        again='Bitte eine Zahl von {a} bis {b} eingeben.',
        stopped='Gestoppt. Danach wurde nichts verschoben; das Protokoll zeigt, was verschoben wurde.',
        bytool='Was gehen würde, Programm für Programm, jeder Ort mit vollem Pfad (größte zuerst):',
        inuse='Gerade in Gebrauch (in den letzten {age} berührt): gelistet und gemessen, NICHT verschoben:',
        places='an {n} Orten',
        running='Laufen gerade: {x}. Sie sind dabei; was sie kürzlich berührt haben, bleibt{b}.',
        head='Alles kommt in den {bin}; nichts wird endgültig gelöscht.',
        admin='Administratorrechte: {a}.   Bereinige für: {home}',
        y='ja',
        n='nein',
        mapped='Karte fertig in {s} s: {i} KI-Programme installiert, {l} mit Resten. Details: {f}',
        checked='... {n} Orte geprüft',
        enter='Drücke Enter, um dieses Fenster zu schließen.',
        checking="Ich prüfe jede Stelle, bevor ich sie wähle (Git-Projekte, Konten, offene Dateien) ...",
    ),
    "pt": dict(
        found="Encontrei {n} ferramentas de IA: {p} instaladas, {l} só deixaram restos.",
        close="Feche primeiro todos os apps de IA (Claude, Codex, Cursor, Antigravity ...). Um app aberto é pulado.",
        ask="O que você quer fazer?",
        m1="Limpeza rápida", d1="só caches e registros, nada de que vá sentir falta",
        m2="Começar do zero", d2="antes de gravar lições novas: conversas antigas, saídas de ferramentas,\n"
           "                                scripts temporários, rascunhos e caches de TODAS as IAs.\n"
           "                                Ficam: programas, ajustes, contas, skills, memória, projetos git",
        m3="Restos", d3="tudo o que as IAs já desinstaladas deixaram",
        m4="Desinstalar IAs", d4="você escolhe quais: desinstaladas e sem nenhum rastro",
        m5="Pacotes inúteis", d5="pacotes sem uso e caches de download de TODOS os programas",
        m6="Modelos baixados", d6="arquivos de modelos de IA (muitas vezes dezenas de GB)",
        m7="Passo a passo", d7="os níveis detalhados 1-5",
        tools="{n} instaladas",
        pick="Digite um número e Enter (só Enter = parar): ",
        nothing="Nada feito.",
        preview="A lista completa está aqui: {f}",
        would="Isso liberaria cerca de {b} de {n} lugares.",
        only_preview="Só pré-visualização - nada foi movido.",
        yes="Digite SIM para mover para a {bin}: ",
        yeswords="SIM YES",
        done="PRONTO. {b} movidos para a {bin} ({n} lugares). {s} pulados (em uso ou protegidos).",
        undo="Mudou de ideia? Está tudo na {bin}: restaure de lá.",
        empty="O espaço é liberado de vez quando você esvazia a {bin}.",
        scripts="Cópia de cada script e nota encontrados no que foi movido: {f}",
        log="Registro: {f}",
        after="Depois: comece a nova lição com  fk capture start --project NOME --lesson MOTIVO",
        rbin="Lixeira", trash="Lixeira",
        mapping="Olhando cada ferramenta de IA do computador (cerca de um minuto) ...",
        binfull='São {b}, mas na {bin} só cabem {r} (o limite é {m}). Quando enche, o Windows apaga PARA SEMPRE o que há de mais antigo nela. Esvazie primeiro o que não precisa, aumente o tamanho (clique direito, Propriedades) ou limpe por partes com --only.',
        again='Digite um número de {a} a {b}.',
        stopped='Parado. Nada mais foi movido; o registro diz o que foi.',
        bytool='O que sairia, ferramenta por ferramenta, cada lugar com o caminho completo (maiores primeiro):',
        inuse='Em uso agora (tocado nas últimas {age}): listado e medido, NÃO movido:',
        places='em {n} lugares',
        running='Abertas agora: {x}. Estão incluídas; o que tocaram há pouco fica{b}.',
        head='Tudo vai para a {bin}; nada é apagado para sempre.',
        admin='Direitos de administrador: {a}.   Limpando para: {home}',
        y='sim',
        n='não',
        mapped='Mapa pronto em {s} s: {i} ferramentas de IA instaladas, {l} com restos. Detalhes: {f}',
        checked='... {n} lugares verificados',
        enter='Pressione Enter para fechar esta janela.',
        checking="Verifico cada lugar antes de escolher (projetos git, contas, arquivos abertos) ...",
    ),
}
LANG = "en"


def detect():
    code = ""
    for var in ("AI_CLEANER_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(var):
            code = os.environ[var]
            break
    if not code and os.name == "nt":
        try:
            import ctypes
            code = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
        except Exception:
            code = ""
    if not code:
        try:
            code = locale.getlocale()[0] or ""
        except Exception:
            code = ""
    code = code.lower()[:2]
    return code if code in TEXT else "en"


def use(lang=None):
    global LANG
    LANG = lang if lang in TEXT else detect()
    return LANG


def t(key, **kw):
    s = TEXT.get(LANG, TEXT["en"]).get(key) or TEXT["en"][key]
    return s.format(**kw) if kw else s


def is_yes(answer):
    """YES in any of the languages counts (a person may read English but answer in their own)."""
    words = {"YES"}
    for lang in TEXT.values():
        words |= set(lang.get("yeswords", "").upper().split())
    return (answer or "").strip().upper() in words


# ---------------------------------------------------------------- v8: say WHAT and WHERE, every time
# Each menu line names the folders it takes; every place left alone or not moved says why, in plain words.
MORE = {
    "en": dict(
        close="AI apps that are running are included: everything is measured; only what they touched in the last {age} stays where it is.",
        checking="Checking every place before choosing it. Kept automatically: git projects, logins and keys, settings, "
                 "memory, skills, model files, links to other drives, and anything changed in the last minutes.",
        d1="caches and logs only: copies the apps rebuild by themselves. Chats, settings and logins stay",
        d3="everything left by AI tools you already uninstalled, older versions left by updates, and downloaded update installers (registry keys are backed up to a .reg file first)",
        d4="you choose which ones: each program is uninstalled and every folder it left goes",
        d5="unused packages and download caches of ALL programs (pip, npm, scoop, winget, brew, apt ...)",
        d6="AI model files (.gguf, .safetensors ...): you download them again if you need them",
        frm="from:",
        more="+{n} more",
        place1="in 1 place",
        shown_of="Shown here: {k} of these {n}. All {n} are in the full list (its path is on the last line below).",
        more_log="...and {n} more places like the ones above; every one, with its full path, is in: {f}",
        promise="Every choice first shows each folder with its full path, then waits for your YES. Nothing moves before that.",
        langask="Language: type its number, or just Enter for {name}: ",
        work_map="mapping every AI tool",
        work_check="checking",
        work_move="moving to the {bin}",
        working="working",
        kept_head="Left alone on purpose: {n} places. Why:",
        notmoved_head="NOT moved: {n} places. Why, and what to do:",
        full="Every path, one per line: {f}",
        done="DONE. {b} moved to the {bin} ({n} places). Not moved: {s} (listed above with the reason).",
        took="Time: {t}.",
        r_git="inside or holding a git project (your code is never touched)",
        r_login="holds logins, keys or passwords",
        r_keep="settings, login, memory, skills or the program itself (always kept)",
        r_inuse="a running AI app used it in the last {age}",
        r_recent="changed in the last minutes",
        r_link="a link, a junction or another drive (could reach elsewhere)",
        r_model="AI model files (option 6 takes them)",
        r_protected="your Documents, Desktop, Downloads or projects",
        r_browser="its web browser is open",
        r_db="part of a database that must stay whole",
        r_session="a conversation still open in the Claude app",
        r_shared="shared with an AI tool you still use",
        r_user="belongs to another user or is outside your home folder",
        r_byhand="found by its name only: check it by hand",
        r_other="other reasons (see the full list)",
        r_locked="a running program has files open in it: close {x} and run this again",
        r_denied="Windows refused access",
        r_gone="it was already gone",
        partial="moved what was free; {n} files still open stay",
    ),
    "ro": dict(
        close="Aplicațiile AI pornite sunt incluse: totul e măsurat; rămâne pe loc doar ce au atins în ultimele {age}.",
        checking="Verific fiecare loc înainte să-l aleg. Păstrate automat: proiecte git, conturi și chei, setări, "
                 "memorie, abilități, modele, legături spre alte discuri și tot ce s-a schimbat în ultimele minute.",
        d1="doar cache și jurnale: copii pe care aplicațiile le refac singure. Conversațiile, setările și conturile rămân",
        d3="tot ce au lăsat programele AI dezinstalate, versiunile vechi rămase după actualizări și kiturile de actualizare descărcate (cheile din registru se salvează întâi într-un .reg)",
        d4="alegi tu care: fiecare program e dezinstalat și pleacă orice folder lăsat de el",
        d5="pachete nefolosite și cache de descărcări ale TUTUROR programelor (pip, npm, scoop, winget, brew, apt ...)",
        d6="fișiere de modele AI (.gguf, .safetensors ...): le descarci din nou dacă îți trebuie",
        frm="de la:",
        more="+încă {n}",
        place1="într-un singur loc",
        shown_of="Aici vezi {k} din aceste {n}. Toate cele {n} sunt în lista completă (calea ei e pe ultima linie de mai jos).",
        more_log="...și încă {n} locuri ca cele de mai sus; toate, cu calea completă, sunt scrise în: {f}",
        promise="Fiecare alegere arată întâi fiecare folder cu calea completă, apoi așteaptă DA de la tine. Nimic nu se mută înainte.",
        langask="Limba: scrie numărul ei, sau doar Enter pentru {name}: ",
        work_map="cartografiez fiecare program AI",
        work_check="verific",
        work_move="mut în {bin}",
        working="lucrează",
        kept_head="Lăsate în pace intenționat: {n} locuri. De ce:",
        notmoved_head="NU s-au mutat: {n} locuri. De ce și ce poți face:",
        full="Toate căile, câte una pe rând: {f}",
        done="GATA. {b} mutați în {bin} ({n} locuri). Nemutate: {s} (mai sus, cu motivul).",
        took="Timp: {t}.",
        r_git="în interiorul unui proiect git sau conține unul (codul tău nu e atins niciodată)",
        r_login="conține conturi, chei sau parole",
        r_keep="setări, cont, memorie, abilități sau programul însuși (păstrate mereu)",
        r_inuse="o aplicație AI pornită l-a folosit în ultimele {age}",
        r_recent="schimbat în ultimele minute",
        r_link="o legătură, o joncțiune sau alt disc (ar putea ajunge în altă parte)",
        r_model="fișiere de modele AI (opțiunea 6 le ia)",
        r_protected="Documents, Desktop, Downloads sau proiectele tale",
        r_browser="browserul lui e deschis",
        r_db="parte dintr-o bază de date care trebuie să rămână întreagă",
        r_session="o conversație încă deschisă în aplicația Claude",
        r_shared="folosit în comun cu un program AI pe care încă îl folosești",
        r_user="aparține altui utilizator sau e în afara folderului tău",
        r_byhand="găsit doar după nume: verifică-l de mână",
        r_other="alte motive (vezi lista completă)",
        r_locked="un program pornit are fișiere deschise acolo: închide {x} și pornește din nou",
        r_denied="Windows a refuzat accesul",
        r_gone="nu mai exista",
        partial="am mutat ce era liber; rămân {n} fișiere încă deschise",
    ),
    "es": dict(
        close="Las apps de IA abiertas se incluyen: todo se mide; solo se queda lo que tocaron en las últimas {age}.",
        checking="Reviso cada lugar antes de elegirlo. Se guardan siempre: proyectos git, cuentas y claves, ajustes, "
                 "memoria, habilidades, modelos, enlaces a otros discos y todo lo cambiado en los últimos minutos.",
        d1="solo caché y registros: copias que las apps rehacen solas. Chats, ajustes y cuentas se quedan",
        d3="todo lo que dejaron las herramientas de IA ya desinstaladas, versiones antiguas de las actualizaciones e instaladores de actualización descargados (el registro se guarda antes en un .reg)",
        d4="tú eliges cuáles: cada programa se desinstala y se va cada carpeta que dejó",
        d5="paquetes sin usar y cachés de descarga de TODOS los programas (pip, npm, scoop, winget, brew, apt ...)",
        d6="archivos de modelos de IA (.gguf, .safetensors ...): los vuelves a bajar si los necesitas",
        frm="de:",
        more="+{n} más",
        place1="en 1 lugar",
        shown_of="Aquí ves {k} de estos {n}. Los {n} están en la lista completa (su ruta está en la última línea de abajo).",
        more_log="...y {n} lugares más como los de arriba; todos, con su ruta completa, están en: {f}",
        promise="Cada opción muestra primero cada carpeta con su ruta completa y espera tu SÍ. Nada se mueve antes.",
        langask="Idioma: escribe su número, o solo Enter para {name}: ",
        work_map="mapeando cada herramienta de IA",
        work_check="revisando",
        work_move="moviendo a la {bin}",
        working="trabajando",
        kept_head="Dejados a propósito: {n} lugares. Por qué:",
        notmoved_head="NO movidos: {n} lugares. Por qué y qué hacer:",
        full="Todas las rutas, una por línea: {f}",
        done="LISTO. {b} movidos a la {bin} ({n} lugares). No movidos: {s} (arriba, con el motivo).",
        took="Tiempo: {t}.",
        r_git="dentro de un proyecto git o contiene uno (tu código nunca se toca)",
        r_login="contiene cuentas, claves o contraseñas",
        r_keep="ajustes, cuenta, memoria, habilidades o el propio programa (siempre se guardan)",
        r_inuse="una app de IA abierta lo usó en las últimas {age}",
        r_recent="cambiado en los últimos minutos",
        r_link="un enlace, una unión u otro disco (podría llegar a otro sitio)",
        r_model="archivos de modelos de IA (la opción 6 los quita)",
        r_protected="tus Documentos, Escritorio, Descargas o proyectos",
        r_browser="su navegador está abierto",
        r_db="parte de una base de datos que debe quedar entera",
        r_session="una conversación aún abierta en la app de Claude",
        r_shared="compartido con una herramienta de IA que aún usas",
        r_user="es de otro usuario o está fuera de tu carpeta",
        r_byhand="encontrado solo por su nombre: revísalo a mano",
        r_other="otros motivos (mira la lista completa)",
        r_locked="un programa abierto tiene archivos abiertos ahí: cierra {x} y vuelve a ejecutarlo",
        r_denied="Windows negó el acceso",
        r_gone="ya no existía",
        partial="moví lo que estaba libre; quedan {n} archivos aún abiertos",
    ),
    "it": dict(
        close="Le app IA aperte sono incluse: tutto viene misurato; resta solo ciò che hanno toccato nelle ultime {age}.",
        checking="Controllo ogni posto prima di sceglierlo. Tenuti sempre: progetti git, account e chiavi, impostazioni, "
                 "memoria, abilità, modelli, collegamenti ad altri dischi e tutto ciò che è cambiato negli ultimi minuti.",
        d1="solo cache e log: copie che le app rifanno da sole. Chat, impostazioni e account restano",
        d3="tutto ciò che hanno lasciato gli strumenti IA già disinstallati, versioni vecchie rimaste dagli aggiornamenti e installer di aggiornamento scaricati (il registro va prima in un .reg)",
        d4="scegli tu quali: ogni programma viene disinstallato e va via ogni cartella lasciata",
        d5="pacchetti inutilizzati e cache di download di TUTTI i programmi (pip, npm, scoop, winget, brew, apt ...)",
        d6="file di modelli IA (.gguf, .safetensors ...): li riscarichi se ti servono",
        frm="da:",
        more="+altri {n}",
        place1="in 1 posto",
        shown_of="Qui vedi {k} di questi {n}. Tutti i {n} sono nella lista completa (il percorso è nell'ultima riga qui sotto).",
        more_log="...e altri {n} posti come quelli sopra; tutti, con il percorso completo, sono in: {f}",
        promise="Ogni scelta mostra prima ogni cartella col percorso completo, poi aspetta il tuo SÌ. Niente si sposta prima.",
        langask="Lingua: scrivi il suo numero, o solo Invio per {name}: ",
        work_map="mappo ogni strumento IA",
        work_check="controllo",
        work_move="sposto nel {bin}",
        working="al lavoro",
        kept_head="Lasciati apposta: {n} posti. Perché:",
        notmoved_head="NON spostati: {n} posti. Perché e cosa fare:",
        full="Tutti i percorsi, uno per riga: {f}",
        done="FATTO. {b} spostati nel {bin} ({n} posti). Non spostati: {s} (sopra, col motivo).",
        took="Tempo: {t}.",
        r_git="dentro un progetto git o ne contiene uno (il tuo codice non viene mai toccato)",
        r_login="contiene account, chiavi o password",
        r_keep="impostazioni, account, memoria, abilità o il programma stesso (sempre tenuti)",
        r_inuse="un'app IA aperta l'ha usato nelle ultime {age}",
        r_recent="cambiato negli ultimi minuti",
        r_link="un collegamento, una giunzione o un altro disco (potrebbe portare altrove)",
        r_model="file di modelli IA (l'opzione 6 li toglie)",
        r_protected="i tuoi Documenti, Desktop, Download o progetti",
        r_browser="il suo browser è aperto",
        r_db="parte di un database che deve restare intero",
        r_session="una conversazione ancora aperta nell'app Claude",
        r_shared="condiviso con uno strumento IA che usi ancora",
        r_user="è di un altro utente o fuori dalla tua cartella",
        r_byhand="trovato solo dal nome: controllalo a mano",
        r_other="altri motivi (vedi l'elenco completo)",
        r_locked="un programma aperto ha file aperti lì: chiudi {x} e rilancia",
        r_denied="Windows ha negato l'accesso",
        r_gone="non c'era più",
        partial="spostato ciò che era libero; restano {n} file ancora aperti",
    ),
    "fr": dict(
        close="Les apps IA ouvertes sont incluses : tout est mesuré ; seul reste ce qu'elles ont touché ces dernières {age}.",
        checking="Je vérifie chaque endroit avant de le choisir. Gardés d'office : projets git, comptes et clés, réglages, "
                 "mémoire, compétences, modèles, liens vers d'autres disques et tout ce qui a changé ces dernières minutes.",
        d1="caches et journaux seulement : des copies que les apps refont seules. Conversations, réglages et comptes restent",
        d3="tout ce qu'ont laissé les outils IA déjà désinstallés, les anciennes versions laissées par les mises à jour et les installateurs de mise à jour téléchargés (le registre est d'abord sauvé dans un .reg)",
        d4="vous choisissez lesquels : chaque programme est désinstallé et chaque dossier laissé part",
        d5="paquets inutilisés et caches de téléchargement de TOUS les programmes (pip, npm, scoop, winget, brew, apt ...)",
        d6="fichiers de modèles IA (.gguf, .safetensors ...) : vous les retéléchargez si besoin",
        frm="de :",
        more="+{n} autres",
        place1="à 1 endroit",
        shown_of="Ici : {k} de ces {n}. Les {n} sont dans la liste complète (son chemin est sur la dernière ligne ci-dessous).",
        more_log="...et {n} autres emplacements comme ceux ci-dessus ; tous, avec leur chemin complet, sont dans : {f}",
        promise="Chaque choix montre d'abord chaque dossier avec son chemin complet, puis attend votre OUI. Rien ne bouge avant.",
        langask="Langue : tapez son numéro, ou juste Entrée pour {name} : ",
        work_map="je cartographie chaque outil IA",
        work_check="vérification",
        work_move="déplacement vers la {bin}",
        working="au travail",
        kept_head="Laissés exprès : {n} endroits. Pourquoi :",
        notmoved_head="NON déplacés : {n} endroits. Pourquoi, et que faire :",
        full="Tous les chemins, un par ligne : {f}",
        done="FINI. {b} déplacés vers la {bin} ({n} endroits). Non déplacés : {s} (ci-dessus, avec la raison).",
        took="Durée : {t}.",
        r_git="dans un projet git ou en contient un (votre code n'est jamais touché)",
        r_login="contient des comptes, clés ou mots de passe",
        r_keep="réglages, compte, mémoire, compétences ou le programme lui-même (toujours gardés)",
        r_inuse="une app IA ouverte l'a utilisé ces dernières {age}",
        r_recent="modifié ces dernières minutes",
        r_link="un lien, une jonction ou un autre disque (pourrait mener ailleurs)",
        r_model="fichiers de modèles IA (l'option 6 les prend)",
        r_protected="vos Documents, Bureau, Téléchargements ou projets",
        r_browser="son navigateur est ouvert",
        r_db="partie d'une base de données qui doit rester entière",
        r_session="une conversation encore ouverte dans l'app Claude",
        r_shared="partagé avec un outil IA que vous utilisez encore",
        r_user="appartient à un autre utilisateur ou hors de votre dossier",
        r_byhand="trouvé seulement par son nom : vérifiez-le à la main",
        r_other="autres raisons (voir la liste complète)",
        r_locked="un programme ouvert y a des fichiers ouverts : fermez {x} et relancez",
        r_denied="Windows a refusé l'accès",
        r_gone="il n'existait déjà plus",
        partial="déplacé ce qui était libre ; {n} fichiers encore ouverts restent",
    ),
    "de": dict(
        close="Laufende KI-Apps sind dabei: alles wird gemessen; nur was sie in den letzten {age} benutzt haben, bleibt liegen.",
        checking="Ich prüfe jeden Ort, bevor ich ihn wähle. Immer behalten: Git-Projekte, Logins und Schlüssel, Einstellungen, "
                 "Gedächtnis, Skills, Modelle, Links auf andere Laufwerke und alles, was sich in den letzten Minuten geändert hat.",
        d1="nur Caches und Logs: Kopien, die die Apps selbst neu bauen. Chats, Einstellungen und Logins bleiben",
        d3="alles, was schon deinstallierte KI-Tools hinterlassen haben, alte Versionen nach Updates und heruntergeladene Update-Installer (Registry wird vorher in eine .reg gesichert)",
        d4="du wählst welche: jedes Programm wird deinstalliert und jeder Ordner, den es hinterließ, geht",
        d5="ungenutzte Pakete und Download-Caches ALLER Programme (pip, npm, scoop, winget, brew, apt ...)",
        d6="KI-Modelldateien (.gguf, .safetensors ...): bei Bedarf lädst du sie neu",
        frm="von:",
        more="+{n} weitere",
        place1="an 1 Ort",
        shown_of="Hier: {k} von diesen {n}. Alle {n} stehen in der vollen Liste (ihr Pfad steht in der letzten Zeile unten).",
        more_log="...und {n} weitere Orte wie die oben; alle, mit vollem Pfad, stehen in: {f}",
        promise="Jede Wahl zeigt zuerst jeden Ordner mit vollem Pfad und wartet dann auf dein JA. Vorher bewegt sich nichts.",
        langask="Sprache: tippe ihre Nummer, oder nur Enter für {name}: ",
        work_map="ich kartiere jedes KI-Tool",
        work_check="prüfe",
        work_move="verschiebe in den {bin}",
        working="arbeitet",
        kept_head="Absichtlich gelassen: {n} Orte. Warum:",
        notmoved_head="NICHT verschoben: {n} Orte. Warum, und was tun:",
        full="Alle Pfade, einer pro Zeile: {f}",
        done="FERTIG. {b} in den {bin} verschoben ({n} Orte). Nicht verschoben: {s} (oben, mit Grund).",
        took="Dauer: {t}.",
        r_git="in einem Git-Projekt oder enthält eins (dein Code wird nie angefasst)",
        r_login="enthält Logins, Schlüssel oder Passwörter",
        r_keep="Einstellungen, Login, Gedächtnis, Skills oder das Programm selbst (immer behalten)",
        r_inuse="eine laufende KI-App hat es in den letzten {age} benutzt",
        r_recent="in den letzten Minuten geändert",
        r_link="ein Link, eine Junction oder ein anderes Laufwerk (könnte woanders hinführen)",
        r_model="KI-Modelldateien (Option 6 nimmt sie)",
        r_protected="deine Dokumente, Desktop, Downloads oder Projekte",
        r_browser="sein Browser ist offen",
        r_db="Teil einer Datenbank, die ganz bleiben muss",
        r_session="ein Gespräch, das in der Claude-App noch offen ist",
        r_shared="geteilt mit einem KI-Tool, das du noch benutzt",
        r_user="gehört einem anderen Benutzer oder liegt außerhalb deines Ordners",
        r_byhand="nur am Namen erkannt: bitte von Hand prüfen",
        r_other="andere Gründe (siehe volle Liste)",
        r_locked="ein laufendes Programm hat dort Dateien offen: schließe {x} und starte neu",
        r_denied="Windows hat den Zugriff verweigert",
        r_gone="war schon weg",
        partial="verschoben, was frei war; {n} noch offene Dateien bleiben",
    ),
    "pt": dict(
        close="Os apps de IA abertos estão incluídos: tudo é medido; só fica o que eles usaram nas últimas {age}.",
        checking="Verifico cada lugar antes de escolher. Mantidos sempre: projetos git, contas e chaves, configurações, "
                 "memória, habilidades, modelos, atalhos para outros discos e tudo o que mudou nos últimos minutos.",
        d1="só cache e registros: cópias que os apps refazem sozinhos. Conversas, configurações e contas ficam",
        d3="tudo o que deixaram as ferramentas de IA já desinstaladas, versões antigas deixadas por atualizações e instaladores de atualização baixados (o registro vai antes para um .reg)",
        d4="você escolhe quais: cada programa é desinstalado e sai cada pasta que ele deixou",
        d5="pacotes sem uso e caches de download de TODOS os programas (pip, npm, scoop, winget, brew, apt ...)",
        d6="arquivos de modelos de IA (.gguf, .safetensors ...): você baixa de novo se precisar",
        frm="de:",
        more="+{n} mais",
        place1="em 1 lugar",
        shown_of="Aqui: {k} destes {n}. Todos os {n} estão na lista completa (o caminho dela está na última linha abaixo).",
        more_log="...e mais {n} locais como os de cima; todos, com o caminho completo, estão em: {f}",
        promise="Cada escolha mostra antes cada pasta com o caminho completo e espera o seu SIM. Nada se move antes.",
        langask="Idioma: digite o número, ou só Enter para {name}: ",
        work_map="mapeando cada ferramenta de IA",
        work_check="verificando",
        work_move="movendo para a {bin}",
        working="trabalhando",
        kept_head="Deixados de propósito: {n} lugares. Por quê:",
        notmoved_head="NÃO movidos: {n} lugares. Por quê e o que fazer:",
        full="Todos os caminhos, um por linha: {f}",
        done="PRONTO. {b} movidos para a {bin} ({n} lugares). Não movidos: {s} (acima, com o motivo).",
        took="Tempo: {t}.",
        r_git="dentro de um projeto git ou contém um (seu código nunca é tocado)",
        r_login="contém contas, chaves ou senhas",
        r_keep="configurações, conta, memória, habilidades ou o próprio programa (sempre mantidos)",
        r_inuse="um app de IA aberto usou nas últimas {age}",
        r_recent="mudou nos últimos minutos",
        r_link="um atalho, uma junção ou outro disco (pode levar a outro lugar)",
        r_model="arquivos de modelos de IA (a opção 6 os leva)",
        r_protected="seus Documentos, Área de trabalho, Downloads ou projetos",
        r_browser="o navegador dele está aberto",
        r_db="parte de um banco de dados que deve ficar inteiro",
        r_session="uma conversa ainda aberta no app Claude",
        r_shared="compartilhado com uma ferramenta de IA que você ainda usa",
        r_user="é de outro usuário ou está fora da sua pasta",
        r_byhand="achado só pelo nome: verifique à mão",
        r_other="outros motivos (veja a lista completa)",
        r_locked="um programa aberto tem arquivos abertos ali: feche {x} e rode de novo",
        r_denied="o Windows negou o acesso",
        r_gone="já não existia",
        partial="movi o que estava livre; ficam {n} arquivos ainda abertos",
    ),
}
for _lang, _words in MORE.items():
    TEXT[_lang].update(_words)

# after a clean: what you can do next, without closing the window
AFTER = {
    "en": dict(
        r_osapp="a Windows app package (C:\\Program Files\\WindowsApps): Windows owns it and nobody may take it over "
                "(that breaks the app for every account). Remove the app itself with option 4",
        do_locked="What you can do: close {x} (also its icon by the clock), then choose \"Try again\" below.",
        do_denied="What you can do: choose \"Start again as administrator\" below; the cleaner then takes ownership "
                  "(takeown + icacls) of these places in your folder and moves them.",
        do_denied_admin="Windows refused even after taking ownership: something holds these files. Restart the "
                        "computer and run the cleaner again.",
        do_outside="These are outside your folder: Windows or another account owns them. The cleaner does not take "
                   "them over.",
        do_gone="Nothing to do: they were already gone.",
        do_other="Each one is in the log, with Windows' own answer.",
        next_head="What now? Type a number and press Enter:",
        n_undo="Put everything back: undo this clean ({b}, {n} places, from the {bin})",
        n_retry="Try again what was in use ({n} places): close {x} first",
        n_admin="Start again as administrator: take ownership and move the {n} refused places",
        n_startup="Stop AI tools starting by themselves ({n}: {x})",
        n_menu="Back to the main menu: pick something else",
        n_close="just Enter = close the window",
        undo_done="Put back: {n} places, {b}, each where it was.",
        undo_clash="Not put back, because something new sits there now (yours stays in the {bin}):",
        undo_missing="Not in the {bin} any more (was it emptied?):",
        retry_done="Moved now: {b} ({n} places). Still in use: {s}.",
        st_head="These AI tools start by themselves when you log in:",
        st_pick="Type the numbers to switch off (for example 1,3), A for all, or just Enter to go back: ",
        st_done="Switched off: {n}. Nothing was deleted. Switch one back on: Task Manager > Startup apps.",
        st_fail="Windows refused: {x} ({e})",
        st_none="No AI tool starts by itself.",
        admin_go="A new window opens as administrator (Windows asks you first). This one can be closed.",
        admin_no="Windows did not open the administrator window.",
    ),
    "ro": dict(
        r_osapp="un pachet de aplicație Windows (C:\\Program Files\\WindowsApps): e al Windows și nu poate fi preluat "
                "(ar strica aplicația pentru toate conturile). Dezinstalează aplicația cu opțiunea 4",
        do_locked="Ce poți face: închide {x} (și iconița de lângă ceas), apoi alege „Încearcă din nou” mai jos.",
        do_denied="Ce poți face: alege „Pornește din nou ca administrator” mai jos; programul preia atunci controlul "
                  "(takeown + icacls) asupra acestor locuri din folderul tău și le mută.",
        do_denied_admin="Windows a refuzat chiar și după preluarea controlului: ceva ține fișierele ocupate. Repornește "
                        "calculatorul și rulează din nou.",
        do_outside="Sunt în afara folderului tău: sunt ale Windows sau ale altui cont. Programul nu le preia.",
        do_gone="Nimic de făcut: nu mai existau.",
        do_other="Fiecare e în jurnal, cu răspunsul dat de Windows.",
        next_head="Și acum? Scrie un număr și apasă Enter:",
        n_undo="Pune totul înapoi: anulează curățenia ({b}, {n} locuri, din {bin})",
        n_retry="Încearcă din nou ce era folosit ({n} locuri): închide întâi {x}",
        n_admin="Pornește din nou ca administrator: preia controlul și mută cele {n} locuri refuzate",
        n_startup="Oprește programele AI care pornesc singure ({n}: {x})",
        n_menu="Înapoi la meniul principal: alege altceva",
        n_close="doar Enter = închide fereastra",
        undo_done="Puse înapoi: {n} locuri, {b}, fiecare unde era.",
        undo_clash="Nu le-am pus înapoi, fiindcă acum e ceva nou acolo (ale tale rămân în {bin}):",
        undo_missing="Nu mai sunt în {bin} (a fost golit?):",
        retry_done="Mutate acum: {b} ({n} locuri). Încă folosite: {s}.",
        st_head="Aceste programe AI pornesc singure când intri în cont:",
        st_pick="Scrie numerele de oprit (de exemplu 1,3), A pentru toate, sau doar Enter ca să te întorci: ",
        st_done="Oprite: {n}. Nu s-a șters nimic. Repornești unul din: Task Manager > Startup apps.",
        st_fail="Windows a refuzat: {x} ({e})",
        st_none="Niciun program AI nu pornește singur.",
        admin_go="Se deschide o fereastră nouă ca administrator (Windows te întreabă întâi). Pe asta o poți închide.",
        admin_no="Windows nu a deschis fereastra de administrator.",
    ),
    "es": dict(
        r_osapp="un paquete de aplicación de Windows (C:\\Program Files\\WindowsApps): es de Windows y nadie puede "
                "tomarlo (rompería la app en todas las cuentas). Desinstala la app con la opción 4",
        do_locked="Qué puedes hacer: cierra {x} (también su icono junto al reloj) y elige «Intentar de nuevo» abajo.",
        do_denied="Qué puedes hacer: elige «Empezar de nuevo como administrador» abajo; el limpiador toma la "
                  "propiedad (takeown + icacls) de estos lugares de tu carpeta y los mueve.",
        do_denied_admin="Windows se negó incluso tras tomar la propiedad: algo tiene estos archivos abiertos. "
                        "Reinicia el equipo y vuelve a ejecutarlo.",
        do_outside="Están fuera de tu carpeta: son de Windows o de otra cuenta. El limpiador no los toma.",
        do_gone="Nada que hacer: ya no existían.",
        do_other="Cada uno está en el registro, con la respuesta de Windows.",
        next_head="¿Y ahora? Escribe un número y pulsa Enter:",
        n_undo="Devolver todo: deshacer esta limpieza ({b}, {n} lugares, desde la {bin})",
        n_retry="Intentar de nuevo lo que estaba en uso ({n} lugares): cierra antes {x}",
        n_admin="Empezar de nuevo como administrador: tomar la propiedad y mover los {n} lugares rechazados",
        n_startup="Impedir que herramientas de IA arranquen solas ({n}: {x})",
        n_menu="Volver al menú principal: elegir otra cosa",
        n_close="solo Enter = cerrar la ventana",
        undo_done="Devueltos: {n} lugares, {b}, cada uno donde estaba.",
        undo_clash="No devueltos, porque ahora hay algo nuevo ahí (los tuyos siguen en la {bin}):",
        undo_missing="Ya no están en la {bin} (¿se vació?):",
        retry_done="Movidos ahora: {b} ({n} lugares). Aún en uso: {s}.",
        st_head="Estas herramientas de IA arrancan solas al iniciar sesión:",
        st_pick="Escribe los números a desactivar (por ejemplo 1,3), A para todos, o solo Enter para volver: ",
        st_done="Desactivados: {n}. No se borró nada. Reactivar: Administrador de tareas > Aplicaciones de arranque.",
        st_fail="Windows se negó: {x} ({e})",
        st_none="Ninguna herramienta de IA arranca sola.",
        admin_go="Se abre una ventana nueva como administrador (Windows te pregunta antes). Puedes cerrar esta.",
        admin_no="Windows no abrió la ventana de administrador.",
    ),
    "it": dict(
        r_osapp="un pacchetto di app di Windows (C:\\Program Files\\WindowsApps): è di Windows e nessuno può "
                "prenderne il controllo (romperebbe l'app per tutti gli account). Disinstalla l'app con l'opzione 4",
        do_locked="Cosa puoi fare: chiudi {x} (anche la sua icona vicino all'orologio), poi scegli «Riprova» qui sotto.",
        do_denied="Cosa puoi fare: scegli «Riparti come amministratore» qui sotto; il pulitore prende la proprietà "
                  "(takeown + icacls) di questi posti nella tua cartella e li sposta.",
        do_denied_admin="Windows ha rifiutato anche dopo la presa di proprietà: qualcosa tiene aperti i file. "
                        "Riavvia il computer ed eseguilo di nuovo.",
        do_outside="Sono fuori dalla tua cartella: appartengono a Windows o a un altro account. Il pulitore non li prende.",
        do_gone="Niente da fare: non c'erano più.",
        do_other="Ognuno è nel registro, con la risposta di Windows.",
        next_head="E adesso? Scrivi un numero e premi Invio:",
        n_undo="Rimetti tutto a posto: annulla questa pulizia ({b}, {n} posti, dal {bin})",
        n_retry="Riprova ciò che era in uso ({n} posti): prima chiudi {x}",
        n_admin="Riparti come amministratore: prendi la proprietà e sposta i {n} posti rifiutati",
        n_startup="Ferma gli strumenti IA che partono da soli ({n}: {x})",
        n_menu="Torna al menu principale: scegli altro",
        n_close="solo Invio = chiudi la finestra",
        undo_done="Rimessi a posto: {n} posti, {b}, ognuno dov'era.",
        undo_clash="Non rimessi, perché ora lì c'è qualcosa di nuovo (i tuoi restano nel {bin}):",
        undo_missing="Non sono più nel {bin} (è stato svuotato?):",
        retry_done="Spostati ora: {b} ({n} posti). Ancora in uso: {s}.",
        st_head="Questi strumenti IA partono da soli all'accesso:",
        st_pick="Scrivi i numeri da disattivare (per esempio 1,3), A per tutti, o solo Invio per tornare: ",
        st_done="Disattivati: {n}. Nulla è stato cancellato. Riattivarne uno: Gestione attività > App di avvio.",
        st_fail="Windows ha rifiutato: {x} ({e})",
        st_none="Nessuno strumento IA parte da solo.",
        admin_go="Si apre una nuova finestra come amministratore (prima Windows te lo chiede). Questa puoi chiuderla.",
        admin_no="Windows non ha aperto la finestra da amministratore.",
    ),
    "fr": dict(
        r_osapp="un paquet d'application Windows (C:\\Program Files\\WindowsApps) : il appartient à Windows et "
                "personne ne peut se l'approprier (cela casserait l'app pour tous les comptes). Désinstallez l'app "
                "avec l'option 4",
        do_locked="Ce que vous pouvez faire : fermez {x} (aussi son icône près de l'horloge), puis choisissez "
                  "« Réessayer » ci-dessous.",
        do_denied="Ce que vous pouvez faire : choisissez « Relancer en administrateur » ci-dessous ; le nettoyeur "
                  "prend alors possession (takeown + icacls) de ces emplacements de votre dossier et les déplace.",
        do_denied_admin="Windows a refusé même après la prise de possession : quelque chose tient ces fichiers. "
                        "Redémarrez l'ordinateur et relancez.",
        do_outside="Ils sont hors de votre dossier : ils appartiennent à Windows ou à un autre compte. Le nettoyeur "
                   "ne se les approprie pas.",
        do_gone="Rien à faire : ils n'existaient plus.",
        do_other="Chacun est dans le journal, avec la réponse de Windows.",
        next_head="Et maintenant ? Tapez un numéro et appuyez sur Entrée :",
        n_undo="Tout remettre : annuler ce nettoyage ({b}, {n} emplacements, depuis la {bin})",
        n_retry="Réessayer ce qui était utilisé ({n} emplacements) : fermez d'abord {x}",
        n_admin="Relancer en administrateur : prendre possession et déplacer les {n} emplacements refusés",
        n_startup="Empêcher les outils IA de démarrer seuls ({n} : {x})",
        n_menu="Retour au menu principal : choisir autre chose",
        n_close="juste Entrée = fermer la fenêtre",
        undo_done="Remis : {n} emplacements, {b}, chacun à sa place.",
        undo_clash="Pas remis, car quelque chose de nouveau s'y trouve (les vôtres restent dans la {bin}) :",
        undo_missing="Plus dans la {bin} (a-t-elle été vidée ?) :",
        retry_done="Déplacés maintenant : {b} ({n} emplacements). Encore utilisés : {s}.",
        st_head="Ces outils IA démarrent seuls à l'ouverture de session :",
        st_pick="Tapez les numéros à désactiver (par exemple 1,3), A pour tous, ou juste Entrée pour revenir : ",
        st_done="Désactivés : {n}. Rien n'a été supprimé. Réactiver : Gestionnaire des tâches > Applications de démarrage.",
        st_fail="Windows a refusé : {x} ({e})",
        st_none="Aucun outil IA ne démarre seul.",
        admin_go="Une nouvelle fenêtre s'ouvre en administrateur (Windows vous le demande d'abord). Celle-ci peut être fermée.",
        admin_no="Windows n'a pas ouvert la fenêtre administrateur.",
    ),
    "de": dict(
        r_osapp="ein Windows-App-Paket (C:\\Program Files\\WindowsApps): Es gehört Windows und darf nicht übernommen "
                "werden (das macht die App für alle Konten kaputt). Entfernen Sie die App mit Option 4",
        do_locked="Was Sie tun können: Schließen Sie {x} (auch das Symbol neben der Uhr) und wählen Sie unten "
                  "„Noch einmal versuchen“.",
        do_denied="Was Sie tun können: Wählen Sie unten „Als Administrator neu starten“; der Cleaner übernimmt dann "
                  "den Besitz (takeown + icacls) dieser Orte in Ihrem Ordner und verschiebt sie.",
        do_denied_admin="Windows hat selbst nach der Besitzübernahme abgelehnt: Etwas hält die Dateien offen. "
                        "Starten Sie den Computer neu und führen Sie ihn erneut aus.",
        do_outside="Sie liegen außerhalb Ihres Ordners: Sie gehören Windows oder einem anderen Konto. Der Cleaner "
                   "übernimmt sie nicht.",
        do_gone="Nichts zu tun: Sie waren schon weg.",
        do_other="Jeder steht im Protokoll, mit der Antwort von Windows.",
        next_head="Und jetzt? Zahl eingeben und Enter drücken:",
        n_undo="Alles zurücklegen: diese Reinigung rückgängig machen ({b}, {n} Orte, aus dem {bin})",
        n_retry="Noch einmal versuchen, was benutzt wurde ({n} Orte): zuerst {x} schließen",
        n_admin="Als Administrator neu starten: Besitz übernehmen und die {n} abgelehnten Orte verschieben",
        n_startup="KI-Tools nicht mehr von selbst starten lassen ({n}: {x})",
        n_menu="Zurück zum Hauptmenü: etwas anderes wählen",
        n_close="nur Enter = Fenster schließen",
        undo_done="Zurückgelegt: {n} Orte, {b}, jeder an seinen Platz.",
        undo_clash="Nicht zurückgelegt, weil dort jetzt etwas Neues liegt (Ihres bleibt im {bin}):",
        undo_missing="Nicht mehr im {bin} (wurde er geleert?):",
        retry_done="Jetzt verschoben: {b} ({n} Orte). Noch benutzt: {s}.",
        st_head="Diese KI-Tools starten von selbst bei der Anmeldung:",
        st_pick="Nummern zum Ausschalten eingeben (zum Beispiel 1,3), A für alle, oder nur Enter für zurück: ",
        st_done="Ausgeschaltet: {n}. Nichts wurde gelöscht. Wieder einschalten: Task-Manager > Autostart-Apps.",
        st_fail="Windows hat abgelehnt: {x} ({e})",
        st_none="Kein KI-Tool startet von selbst.",
        admin_go="Ein neues Fenster öffnet sich als Administrator (Windows fragt zuerst). Dieses kann geschlossen werden.",
        admin_no="Windows hat das Administratorfenster nicht geöffnet.",
    ),
    "pt": dict(
        r_osapp="um pacote de app do Windows (C:\\Program Files\\WindowsApps): é do Windows e ninguém pode assumir o "
                "controle (quebraria o app para todas as contas). Desinstale o app com a opção 4",
        do_locked="O que você pode fazer: feche {x} (também o ícone ao lado do relógio) e escolha «Tentar de novo» abaixo.",
        do_denied="O que você pode fazer: escolha «Recomeçar como administrador» abaixo; o limpador assume a posse "
                  "(takeown + icacls) desses lugares da sua pasta e os move.",
        do_denied_admin="O Windows recusou mesmo depois de assumir a posse: algo mantém os arquivos abertos. "
                        "Reinicie o computador e rode de novo.",
        do_outside="Estão fora da sua pasta: são do Windows ou de outra conta. O limpador não os assume.",
        do_gone="Nada a fazer: já não existiam.",
        do_other="Cada um está no registro, com a resposta do Windows.",
        next_head="E agora? Digite um número e pressione Enter:",
        n_undo="Devolver tudo: desfazer esta limpeza ({b}, {n} lugares, da {bin})",
        n_retry="Tentar de novo o que estava em uso ({n} lugares): feche {x} antes",
        n_admin="Recomeçar como administrador: assumir a posse e mover os {n} lugares recusados",
        n_startup="Impedir ferramentas de IA de iniciar sozinhas ({n}: {x})",
        n_menu="Voltar ao menu principal: escolher outra coisa",
        n_close="só Enter = fechar a janela",
        undo_done="Devolvidos: {n} lugares, {b}, cada um onde estava.",
        undo_clash="Não devolvidos, porque agora há algo novo lá (os seus ficam na {bin}):",
        undo_missing="Não estão mais na {bin} (foi esvaziada?):",
        retry_done="Movidos agora: {b} ({n} lugares). Ainda em uso: {s}.",
        st_head="Estas ferramentas de IA iniciam sozinhas quando você entra:",
        st_pick="Digite os números para desligar (por exemplo 1,3), A para todos, ou só Enter para voltar: ",
        st_done="Desligados: {n}. Nada foi apagado. Religar: Gerenciador de Tarefas > Aplicativos de inicialização.",
        st_fail="O Windows recusou: {x} ({e})",
        st_none="Nenhuma ferramenta de IA inicia sozinha.",
        admin_go="Abre-se uma janela nova como administrador (o Windows pergunta antes). Esta pode ser fechada.",
        admin_no="O Windows não abriu a janela de administrador.",
    ),
}
ON = {
    "en": dict(n_starton="Switch back on what this cleaner switched off ({n}: {x})",
               st_on_head="Switched off by this cleaner earlier:",
               st_on_pick="Type the numbers to switch back on (for example 1,3), A for all, or just Enter to go back: ",
               st_on_done="Switched back on: {n}."),
    "ro": dict(n_starton="Pornește la loc ce a oprit acest program ({n}: {x})",
               st_on_head="Oprite mai devreme de acest program:",
               st_on_pick="Scrie numerele de pornit la loc (de exemplu 1,3), A pentru toate, sau doar Enter ca să te întorci: ",
               st_on_done="Pornite la loc: {n}."),
    "es": dict(n_starton="Volver a activar lo que este limpiador desactivó ({n}: {x})",
               st_on_head="Desactivados antes por este limpiador:",
               st_on_pick="Escribe los números a reactivar (por ejemplo 1,3), A para todos, o solo Enter para volver: ",
               st_on_done="Reactivados: {n}."),
    "it": dict(n_starton="Riattiva ciò che questo pulitore ha disattivato ({n}: {x})",
               st_on_head="Disattivati prima da questo pulitore:",
               st_on_pick="Scrivi i numeri da riattivare (per esempio 1,3), A per tutti, o solo Invio per tornare: ",
               st_on_done="Riattivati: {n}."),
    "fr": dict(n_starton="Réactiver ce que ce nettoyeur a désactivé ({n} : {x})",
               st_on_head="Désactivés plus tôt par ce nettoyeur :",
               st_on_pick="Tapez les numéros à réactiver (par exemple 1,3), A pour tous, ou juste Entrée pour revenir : ",
               st_on_done="Réactivés : {n}."),
    "de": dict(n_starton="Wieder einschalten, was dieser Cleaner ausgeschaltet hat ({n}: {x})",
               st_on_head="Früher von diesem Cleaner ausgeschaltet:",
               st_on_pick="Nummern zum Einschalten eingeben (zum Beispiel 1,3), A für alle, oder nur Enter für zurück: ",
               st_on_done="Wieder eingeschaltet: {n}."),
    "pt": dict(n_starton="Religar o que este limpador desligou ({n}: {x})",
               st_on_head="Desligados antes por este limpador:",
               st_on_pick="Digite os números para religar (por exemplo 1,3), A para todos, ou só Enter para voltar: ",
               st_on_done="Religados: {n}."),
}
for _lang, _words in ON.items():
    AFTER[_lang].update(_words)
for _lang, _words in AFTER.items():
    TEXT[_lang].update(_words)

NATIVE = [("en", "English"), ("ro", "Română"), ("es", "Español"), ("it", "Italiano"), ("fr", "Français"),
          ("de", "Deutsch"), ("pt", "Português")]


# Choice 4 (uninstall): every program with its places, in the reader's language.
RM = {
    "en": dict(
        rm_head="Which AI programs do you NOT want any more? Each one is uninstalled and every trace of it goes to the {bin}.",
        rm_left_head="Uninstalled, but they left traces on this computer ({n}):",
        rm_inst_head="Installed now ({n}):",
        rm_web="website data in the browser",
        rm_regs="and {n} registry keys (saved to a .reg file first)",
        rm_models="Not in this list: downloaded models ({x}). They are files that LM Studio or another program uses, not programs. Choice 6 shows each one with its full path.",
        rm_how="Type the numbers with commas (for example 1,3), or L for every program that is not installed, then Enter.",
        rm_web_head="Only website data in the browser ({n}): you used their website; the program is not installed:",
        rm_nothing_moves="nothing of it would move (the reason is on the next line)",
        rm_stays="stays: {n} - {why}",
        rm_ask="Your choice (just Enter to go back): ",
        rm_none="Nothing chosen. Nothing done.",
        rm_nothing="Nothing done.",
        rm_close="Close these first (also their icon next to the clock): {x}",
        rm_closed="Press Enter when they are closed, or type Q to stop: ",
        rm_sum="Removing {x}: {a} uninstall commands, {b} in {n} places, {r} registry keys.",
        rm_list="The full list is here: {f}",
        rm_prev="Preview only - nothing was changed.",
        rm_yes="Type YES to uninstall them and move every trace to the {bin}: ",
        rm_un="uninstalling: {x} ...",
    ),
    "ro": dict(
        rm_head="Ce programe AI nu mai vrei? Fiecare e dezinstalat și orice urmă a lui ajunge în {bin}.",
        rm_left_head="Dezinstalate, dar au lăsat urme pe calculator ({n}):",
        rm_inst_head="Instalate acum ({n}):",
        rm_web="date de site în browser",
        rm_regs="și {n} chei din registru (salvate întâi într-un .reg)",
        rm_models="Nu sunt în listă: modelele descărcate ({x}). Sunt fișiere folosite de LM Studio sau de alt program, nu programe. Opțiunea 6 le arată pe fiecare, cu calea completă.",
        rm_how="Scrie numerele cu virgulă (de exemplu 1,3) sau L pentru toate care nu sunt instalate, apoi Enter.",
        rm_web_head="Doar date de site în browser ({n}): ai folosit site-ul lor; programul nu e instalat:",
        rm_nothing_moves="nu s-ar muta nimic de la el (motivul e pe rândul următor)",
        rm_stays="rămân: {n} - {why}",
        rm_ask="Alegerea ta (doar Enter = înapoi): ",
        rm_none="N-ai ales nimic. Nu am făcut nimic.",
        rm_nothing="Nu am făcut nimic.",
        rm_close="Închide întâi (și iconița lor de lângă ceas): {x}",
        rm_closed="Apasă Enter după ce le-ai închis, sau scrie Q ca să te oprești: ",
        rm_sum="Dezinstalez {x}: {a} comenzi de dezinstalare, {b} din {n} locuri, {r} chei din registru.",
        rm_list="Lista completă e aici: {f}",
        rm_prev="Doar previzualizare - nu am schimbat nimic.",
        rm_yes="Scrie DA ca să le dezinstalez și să mut orice urmă în {bin}: ",
        rm_un="dezinstalez: {x} ...",
    ),
    "es": dict(
        rm_head="¿Qué programas de IA ya NO quieres? Cada uno se desinstala y todo rastro suyo va a la {bin}.",
        rm_left_head="Desinstalados, pero dejaron rastros en este equipo ({n}):",
        rm_inst_head="Instalados ahora ({n}):",
        rm_web="datos del sitio en el navegador",
        rm_regs="y {n} claves del registro (guardadas antes en un .reg)",
        rm_models="No están en esta lista: los modelos descargados ({x}). Son archivos que usa LM Studio u otro programa, no programas. La opción 6 muestra cada uno con su ruta completa.",
        rm_how="Escribe los números con comas (por ejemplo 1,3), o L para todos los que no están instalados, y Enter.",
        rm_web_head="Solo datos del sitio en el navegador ({n}): usaste su sitio web; el programa no está instalado:",
        rm_nothing_moves="no se movería nada suyo (el motivo está en la línea siguiente)",
        rm_stays="se quedan: {n} - {why}",
        rm_ask="Tu elección (solo Enter = volver): ",
        rm_none="No elegiste nada. No hice nada.",
        rm_nothing="No hice nada.",
        rm_close="Cierra primero (también su icono junto al reloj): {x}",
        rm_closed="Pulsa Enter cuando estén cerrados, o escribe Q para parar: ",
        rm_sum="Quito {x}: {a} órdenes de desinstalación, {b} en {n} lugares, {r} claves del registro.",
        rm_list="La lista completa está aquí: {f}",
        rm_prev="Solo vista previa - no cambié nada.",
        rm_yes="Escribe SÍ para desinstalarlos y mover todo rastro a la {bin}: ",
        rm_un="desinstalando: {x} ...",
    ),
    "it": dict(
        rm_head="Quali programmi di IA NON vuoi più? Ognuno viene disinstallato e ogni sua traccia va nel {bin}.",
        rm_left_head="Disinstallati, ma hanno lasciato tracce su questo computer ({n}):",
        rm_inst_head="Installati ora ({n}):",
        rm_web="dati del sito nel browser",
        rm_regs="e {n} chiavi di registro (salvate prima in un .reg)",
        rm_models="Non sono in questa lista: i modelli scaricati ({x}). Sono file usati da LM Studio o da un altro programma, non programmi. La scelta 6 mostra ognuno con il percorso completo.",
        rm_how="Scrivi i numeri con le virgole (per esempio 1,3), o L per tutti quelli non installati, poi Invio.",
        rm_web_head="Solo dati del sito nel browser ({n}): hai usato il loro sito; il programma non è installato:",
        rm_nothing_moves="non verrebbe spostato nulla (il motivo è nella riga seguente)",
        rm_stays="restano: {n} - {why}",
        rm_ask="La tua scelta (solo Invio = indietro): ",
        rm_none="Nessuna scelta. Non ho fatto nulla.",
        rm_nothing="Non ho fatto nulla.",
        rm_close="Chiudi prima (anche la loro icona vicino all'orologio): {x}",
        rm_closed="Premi Invio quando sono chiusi, o scrivi Q per fermarti: ",
        rm_sum="Rimuovo {x}: {a} comandi di disinstallazione, {b} in {n} posti, {r} chiavi di registro.",
        rm_list="L'elenco completo è qui: {f}",
        rm_prev="Solo anteprima - non ho cambiato nulla.",
        rm_yes="Scrivi SÌ per disinstallarli e spostare ogni traccia nel {bin}: ",
        rm_un="disinstallo: {x} ...",
    ),
    "fr": dict(
        rm_head="Quels programmes d'IA ne voulez-vous PLUS ? Chacun est désinstallé et toute trace part dans la {bin}.",
        rm_left_head="Désinstallés, mais ils ont laissé des traces sur cet ordinateur ({n}) :",
        rm_inst_head="Installés maintenant ({n}) :",
        rm_web="données du site dans le navigateur",
        rm_regs="et {n} clés de registre (enregistrées d'abord dans un .reg)",
        rm_models="Pas dans cette liste : les modèles téléchargés ({x}). Ce sont des fichiers utilisés par LM Studio ou un autre programme, pas des programmes. Le choix 6 montre chacun avec son chemin complet.",
        rm_how="Tapez les numéros séparés par des virgules (par exemple 1,3), ou L pour tous ceux qui ne sont pas installés, puis Entrée.",
        rm_web_head="Seulement des données de site dans le navigateur ({n}) : vous avez utilisé leur site ; le programme n'est pas installé :",
        rm_nothing_moves="rien ne serait déplacé (la raison est sur la ligne suivante)",
        rm_stays="restent : {n} - {why}",
        rm_ask="Votre choix (juste Entrée = retour) : ",
        rm_none="Rien choisi. Rien fait.",
        rm_nothing="Rien fait.",
        rm_close="Fermez d'abord (aussi leur icône près de l'horloge) : {x}",
        rm_closed="Appuyez sur Entrée quand ils sont fermés, ou tapez Q pour arrêter : ",
        rm_sum="Je retire {x} : {a} commandes de désinstallation, {b} à {n} endroits, {r} clés de registre.",
        rm_list="La liste complète est ici : {f}",
        rm_prev="Aperçu seulement - rien n'a changé.",
        rm_yes="Tapez OUI pour les désinstaller et mettre toute trace dans la {bin} : ",
        rm_un="désinstallation : {x} ...",
    ),
    "de": dict(
        rm_head="Welche KI-Programme willst du NICHT mehr? Jedes wird deinstalliert und jede Spur kommt in den {bin}.",
        rm_left_head="Deinstalliert, aber mit Spuren auf diesem Computer ({n}):",
        rm_inst_head="Jetzt installiert ({n}):",
        rm_web="Website-Daten im Browser",
        rm_regs="und {n} Registry-Schlüssel (zuerst in einer .reg gesichert)",
        rm_models="Nicht in dieser Liste: heruntergeladene Modelle ({x}). Das sind Dateien, die LM Studio oder ein anderes Programm nutzt, keine Programme. Auswahl 6 zeigt jedes mit vollem Pfad.",
        rm_how="Gib die Nummern mit Kommas ein (zum Beispiel 1,3) oder L für alle, die nicht installiert sind, dann Enter.",
        rm_web_head="Nur Website-Daten im Browser ({n}): du hast ihre Website benutzt; das Programm ist nicht installiert:",
        rm_nothing_moves="davon würde nichts verschoben (der Grund steht in der nächsten Zeile)",
        rm_stays="bleiben: {n} - {why}",
        rm_ask="Deine Wahl (nur Enter = zurück): ",
        rm_none="Nichts gewählt. Nichts getan.",
        rm_nothing="Nichts getan.",
        rm_close="Schließe zuerst (auch ihr Symbol neben der Uhr): {x}",
        rm_closed="Drücke Enter, wenn sie geschlossen sind, oder tippe Q zum Aufhören: ",
        rm_sum="Entferne {x}: {a} Deinstallationsbefehle, {b} an {n} Orten, {r} Registry-Schlüssel.",
        rm_list="Die volle Liste ist hier: {f}",
        rm_prev="Nur Vorschau - nichts geändert.",
        rm_yes="Tippe JA, um sie zu deinstallieren und jede Spur in den {bin} zu verschieben: ",
        rm_un="deinstalliere: {x} ...",
    ),
    "pt": dict(
        rm_head="Que programas de IA você NÃO quer mais? Cada um é desinstalado e todo rastro dele vai para a {bin}.",
        rm_left_head="Desinstalados, mas deixaram rastros neste computador ({n}):",
        rm_inst_head="Instalados agora ({n}):",
        rm_web="dados do site no navegador",
        rm_regs="e {n} chaves do registro (salvas antes num .reg)",
        rm_models="Não estão nesta lista: os modelos baixados ({x}). São arquivos usados pelo LM Studio ou outro programa, não programas. A opção 6 mostra cada um com o caminho completo.",
        rm_how="Digite os números com vírgulas (por exemplo 1,3), ou L para todos os que não estão instalados, e Enter.",
        rm_web_head="Só dados do site no navegador ({n}): você usou o site deles; o programa não está instalado:",
        rm_nothing_moves="nada dele seria movido (o motivo está na linha seguinte)",
        rm_stays="ficam: {n} - {why}",
        rm_ask="Sua escolha (só Enter = voltar): ",
        rm_none="Nada escolhido. Nada feito.",
        rm_nothing="Nada feito.",
        rm_close="Feche primeiro (também o ícone perto do relógio): {x}",
        rm_closed="Aperte Enter quando estiverem fechados, ou digite Q para parar: ",
        rm_sum="Removendo {x}: {a} comandos de desinstalação, {b} em {n} lugares, {r} chaves do registro.",
        rm_list="A lista completa está aqui: {f}",
        rm_prev="Só prévia - nada foi mudado.",
        rm_yes="Digite SIM para desinstalá-los e mover todo rastro para a {bin}: ",
        rm_un="desinstalando: {x} ...",
    ),
}
for _lang, _words in RM.items():
    TEXT[_lang].update(_words)


for _lang, _words in {'en': {'rm_models': 'Not offered here: model names ({n}). They are not programs; each line says what was found and where. Model files: choice 6.', 'rm_gone': 'Were on this computer, nothing of them is left on disk ({n}): nothing to remove', 'rm_k_model': "a model file in LM Studio's folder", 'rm_k_name': 'found by its name only: check it', 'rm_k_other': 'found here'}, 'ro': {'rm_models': 'Nu le ofer aici: nume de modele ({n}). Nu sunt programe; fiecare rând spune ce am găsit și unde. Fișierele de modele: opțiunea 6.', 'rm_gone': 'Au fost pe calculator, nu a mai rămas nimic de la ele pe disc ({n}): nimic de șters', 'rm_k_model': 'fișier de model în folderul LM Studio', 'rm_k_name': 'găsit doar după nume: verifică-l', 'rm_k_other': 'găsit aici'}, 'es': {'rm_models': 'No se ofrecen aquí: nombres de modelos ({n}). No son programas; cada línea dice qué se encontró y dónde. Archivos de modelos: opción 6.', 'rm_gone': 'Estuvieron en este equipo, no queda nada de ellos en el disco ({n}): nada que quitar', 'rm_k_model': 'un archivo de modelo en la carpeta de LM Studio', 'rm_k_name': 'encontrado solo por el nombre: revísalo', 'rm_k_other': 'encontrado aquí'}, 'it': {'rm_models': 'Non offerti qui: nomi di modelli ({n}). Non sono programmi; ogni riga dice cosa è stato trovato e dove. File dei modelli: scelta 6.', 'rm_gone': 'Erano su questo computer, non ne resta nulla sul disco ({n}): niente da rimuovere', 'rm_k_model': 'un file di modello nella cartella di LM Studio', 'rm_k_name': 'trovato solo per nome: controllalo', 'rm_k_other': 'trovato qui'}, 'fr': {'rm_models': 'Pas proposés ici : noms de modèles ({n}). Ce ne sont pas des programmes ; chaque ligne dit ce qui a été trouvé et où. Fichiers de modèles : choix 6.', 'rm_gone': "Étaient sur cet ordinateur, il n'en reste rien sur le disque ({n}) : rien à retirer", 'rm_k_model': 'un fichier de modèle dans le dossier de LM Studio', 'rm_k_name': 'trouvé seulement par son nom : vérifiez-le', 'rm_k_other': 'trouvé ici'}, 'de': {'rm_models': 'Hier nicht angeboten: Modellnamen ({n}). Das sind keine Programme; jede Zeile sagt, was wo gefunden wurde. Modelldateien: Auswahl 6.', 'rm_gone': 'Waren auf diesem Computer, davon ist nichts mehr auf der Platte ({n}): nichts zu entfernen', 'rm_k_model': 'eine Modelldatei im Ordner von LM Studio', 'rm_k_name': 'nur am Namen gefunden: prüfe es', 'rm_k_other': 'hier gefunden'}, 'pt': {'rm_models': 'Não oferecidos aqui: nomes de modelos ({n}). Não são programas; cada linha diz o que foi encontrado e onde. Arquivos de modelos: opção 6.', 'rm_gone': 'Estiveram neste computador, não sobrou nada deles no disco ({n}): nada a remover', 'rm_k_model': 'um arquivo de modelo na pasta do LM Studio', 'rm_k_name': 'encontrado só pelo nome: confira', 'rm_k_other': 'encontrado aqui'}}.items():
    TEXT[_lang].update(_words)


# Choice 5 (packages), choice 7 (levels) and the end screen of choices 4 and 5.
for _lang, _words in {'en': {'lv1n': 'Safe clean', 'lv1d': 'caches, logs, crash dumps, temporary agent files', 'lv2n': '+ scratchpads', 'lv2d': 'also plans, to-do lists, checkpoints, artifacts, tool output', 'lv3n': '+ conversations', 'lv3d': 'also chat history, transcripts and their databases', 'lv4n': '+ leftovers', 'lv4d': 'also everything left by AI programs that are no longer installed', 'lv5n': '+ models', 'lv5d': 'also downloaded model files', 'pk_ask': 'Asking the package systems (pip, npm, scoop, winget ...) what they left behind (up to a few minutes) ...', 'pk_cmds': 'Package-system commands ({n}); they remove for good, install again to get something back:', 'pk_dirs': 'Folders that go to the {bin} ({n}):', 'pk_sum': '{a} commands and {n} folders, about {b}.', 'pk_yes': 'Type YES to run them: ', 'pk_run': 'running: {x} ...', 'fin_fail': 'Not done ({n}), each with the reason:', 'fin_done': 'DONE. About {b} freed or moved to the {bin}. {n} done, {s} not done.', 'fin_empty': 'Empty the {bin} to get the space for good.', 'fin_log': 'Log: {f}'}, 'ro': {'lv1n': 'Curățenie sigură', 'lv1d': 'cache, jurnale, rapoarte de erori, fișiere temporare ale agenților', 'lv2n': '+ ciorne', 'lv2d': 'în plus planuri, liste de sarcini, puncte de salvare, rezultate de unelte', 'lv3n': '+ conversații', 'lv3d': 'în plus istoricul conversațiilor, transcrierile și bazele lor de date', 'lv4n': '+ resturi', 'lv4d': 'în plus tot ce au lăsat programele AI care nu mai sunt instalate', 'lv5n': '+ modele', 'lv5d': 'în plus fișierele de modele descărcate', 'pk_ask': 'Întreb programele de pachete (pip, npm, scoop, winget ...) ce au lăsat în urmă (până la câteva minute) ...', 'pk_cmds': 'Comenzi ale programelor de pachete ({n}); șterg definitiv, reinstalezi ca să recuperezi ceva:', 'pk_dirs': 'Foldere care ajung în {bin} ({n}):', 'pk_sum': '{a} comenzi și {n} foldere, cam {b}.', 'pk_yes': 'Scrie DA ca să le rulez: ', 'pk_run': 'rulez: {x} ...', 'fin_fail': 'Nefăcute ({n}), fiecare cu motivul:', 'fin_done': 'GATA. Cam {b} eliberați sau mutați în {bin}. {n} făcute, {s} nefăcute.', 'fin_empty': 'Golește {bin} ca să eliberezi spațiul definitiv.', 'fin_log': 'Jurnal: {f}'}, 'es': {'lv1n': 'Limpieza segura', 'lv1d': 'caché, registros, volcados de errores, archivos temporales de agentes', 'lv2n': '+ borradores', 'lv2d': 'además planes, listas de tareas, puntos de control, resultados de herramientas', 'lv3n': '+ conversaciones', 'lv3d': 'además historial de chat, transcripciones y sus bases de datos', 'lv4n': '+ restos', 'lv4d': 'además todo lo que dejaron los programas de IA que ya no están instalados', 'lv5n': '+ modelos', 'lv5d': 'además los archivos de modelos descargados', 'pk_ask': 'Pregunto a los sistemas de paquetes (pip, npm, scoop, winget ...) qué dejaron (hasta unos minutos) ...', 'pk_cmds': 'Órdenes de los sistemas de paquetes ({n}); borran para siempre, reinstala para recuperar algo:', 'pk_dirs': 'Carpetas que van a la {bin} ({n}):', 'pk_sum': '{a} órdenes y {n} carpetas, unos {b}.', 'pk_yes': 'Escribe SÍ para ejecutarlas: ', 'pk_run': 'ejecutando: {x} ...', 'fin_fail': 'No hecho ({n}), cada uno con el motivo:', 'fin_done': 'HECHO. Unos {b} liberados o movidos a la {bin}. {n} hechos, {s} sin hacer.', 'fin_empty': 'Vacía la {bin} para liberar el espacio del todo.', 'fin_log': 'Registro: {f}'}, 'it': {'lv1n': 'Pulizia sicura', 'lv1d': 'cache, log, rapporti di errore, file temporanei degli agenti', 'lv2n': '+ bozze', 'lv2d': 'anche piani, liste di cose da fare, punti di ripristino, risultati degli strumenti', 'lv3n': '+ conversazioni', 'lv3d': 'anche cronologia chat, trascrizioni e i loro database', 'lv4n': '+ resti', 'lv4d': 'anche tutto ciò che hanno lasciato i programmi di IA non più installati', 'lv5n': '+ modelli', 'lv5d': 'anche i file dei modelli scaricati', 'pk_ask': 'Chiedo ai sistemi di pacchetti (pip, npm, scoop, winget ...) cosa hanno lasciato (fino a qualche minuto) ...', 'pk_cmds': 'Comandi dei sistemi di pacchetti ({n}); cancellano per sempre, reinstalla per riavere qualcosa:', 'pk_dirs': 'Cartelle che vanno nel {bin} ({n}):', 'pk_sum': '{a} comandi e {n} cartelle, circa {b}.', 'pk_yes': 'Scrivi SÌ per eseguirli: ', 'pk_run': 'eseguo: {x} ...', 'fin_fail': 'Non fatti ({n}), ognuno con il motivo:', 'fin_done': 'FATTO. Circa {b} liberati o spostati nel {bin}. {n} fatti, {s} non fatti.', 'fin_empty': 'Svuota il {bin} per liberare lo spazio del tutto.', 'fin_log': 'Registro: {f}'}, 'fr': {'lv1n': 'Nettoyage sûr', 'lv1d': 'cache, journaux, rapports de plantage, fichiers temporaires des agents', 'lv2n': '+ brouillons', 'lv2d': "aussi plans, listes de tâches, points de reprise, résultats d'outils", 'lv3n': '+ conversations', 'lv3d': 'aussi historique des discussions, transcriptions et leurs bases de données', 'lv4n': '+ restes', 'lv4d': "aussi tout ce qu'ont laissé les programmes d'IA qui ne sont plus installés", 'lv5n': '+ modèles', 'lv5d': 'aussi les fichiers de modèles téléchargés', 'pk_ask': "Je demande aux gestionnaires de paquets (pip, npm, scoop, winget ...) ce qu'ils ont laissé (jusqu'à quelques minutes) ...", 'pk_cmds': 'Commandes des gestionnaires de paquets ({n}) ; elles suppriment pour de bon, réinstallez pour récupérer :', 'pk_dirs': 'Dossiers qui vont dans la {bin} ({n}) :', 'pk_sum': '{a} commandes et {n} dossiers, environ {b}.', 'pk_yes': 'Tapez OUI pour les lancer : ', 'pk_run': 'exécution : {x} ...', 'fin_fail': 'Pas fait ({n}), chacun avec la raison :', 'fin_done': 'TERMINÉ. Environ {b} libérés ou déplacés dans la {bin}. {n} faits, {s} pas faits.', 'fin_empty': "Videz la {bin} pour libérer l'espace pour de bon.", 'fin_log': 'Journal : {f}'}, 'de': {'lv1n': 'Sichere Reinigung', 'lv1d': 'Cache, Protokolle, Absturzberichte, temporäre Dateien der Agenten', 'lv2n': '+ Entwürfe', 'lv2d': 'auch Pläne, Aufgabenlisten, Sicherungspunkte, Werkzeugausgaben', 'lv3n': '+ Gespräche', 'lv3d': 'auch Chatverlauf, Mitschriften und ihre Datenbanken', 'lv4n': '+ Reste', 'lv4d': 'auch alles, was nicht mehr installierte KI-Programme hinterlassen haben', 'lv5n': '+ Modelle', 'lv5d': 'auch heruntergeladene Modelldateien', 'pk_ask': 'Ich frage die Paketsysteme (pip, npm, scoop, winget ...), was sie hinterlassen haben (bis zu ein paar Minuten) ...', 'pk_cmds': 'Befehle der Paketsysteme ({n}); sie löschen endgültig, installiere neu, um etwas zurückzubekommen:', 'pk_dirs': 'Ordner, die in den {bin} kommen ({n}):', 'pk_sum': '{a} Befehle und {n} Ordner, etwa {b}.', 'pk_yes': 'Tippe JA, um sie auszuführen: ', 'pk_run': 'führe aus: {x} ...', 'fin_fail': 'Nicht erledigt ({n}), jeweils mit Grund:', 'fin_done': 'FERTIG. Etwa {b} frei oder in den {bin} verschoben. {n} erledigt, {s} nicht erledigt.', 'fin_empty': 'Leere den {bin}, um den Platz endgültig frei zu bekommen.', 'fin_log': 'Protokoll: {f}'}, 'pt': {'lv1n': 'Limpeza segura', 'lv1d': 'cache, registros, relatórios de falha, arquivos temporários dos agentes', 'lv2n': '+ rascunhos', 'lv2d': 'também planos, listas de tarefas, pontos de restauração, saídas de ferramentas', 'lv3n': '+ conversas', 'lv3d': 'também histórico de chat, transcrições e seus bancos de dados', 'lv4n': '+ restos', 'lv4d': 'também tudo o que deixaram os programas de IA que não estão mais instalados', 'lv5n': '+ modelos', 'lv5d': 'também os arquivos de modelos baixados', 'pk_ask': 'Perguntando aos sistemas de pacotes (pip, npm, scoop, winget ...) o que deixaram para trás (até alguns minutos) ...', 'pk_cmds': 'Comandos dos sistemas de pacotes ({n}); apagam de vez, reinstale para recuperar algo:', 'pk_dirs': 'Pastas que vão para a {bin} ({n}):', 'pk_sum': '{a} comandos e {n} pastas, cerca de {b}.', 'pk_yes': 'Digite SIM para executá-los: ', 'pk_run': 'executando: {x} ...', 'fin_fail': 'Não feito ({n}), cada um com o motivo:', 'fin_done': 'PRONTO. Cerca de {b} liberados ou movidos para a {bin}. {n} feitos, {s} não feitos.', 'fin_empty': 'Esvazie a {bin} para liberar o espaço de vez.', 'fin_log': 'Registro: {f}'}}.items():
    TEXT[_lang].update(_words)


# Choice 6: each model on its own line.
for _lang, _words in {'en': {'md_head': 'Downloaded models ({n}), each on its own line, the ones unused the longest first:', 'md_noask': 'LM Studio is not running, so no model is loaded in it right now.', 'md_loaded': 'LOADED NOW: stays (eject it in LM Studio first)', 'md_last': 'last used {d} ({n})', 'md_today': 'today', 'md_days': '{n} days ago', 'md_unknown': 'last use unknown', 'md_empty': 'empty folder: no model file in it', 'md_helper': 'only the helper file for pictures (mmproj) is left; the model itself is gone', 'md_how': 'Type the numbers of the models to move to the bin (for example 1,3), then Enter.'}, 'ro': {'md_head': 'Modele descărcate ({n}), fiecare pe rândul lui, cele nefolosite de cel mai mult timp sus:', 'md_noask': 'LM Studio nu rulează, deci acum nu are niciun model încărcat.', 'md_loaded': 'ÎNCĂRCAT ACUM: rămâne (scoate-l întâi din LM Studio, cu Eject)', 'md_last': 'folosit ultima dată {d} ({n})', 'md_today': 'azi', 'md_days': 'acum {n} zile', 'md_unknown': 'ultima folosire nu se știe', 'md_empty': 'folder gol: niciun fișier de model în el', 'md_helper': 'a rămas doar fișierul ajutător pentru imagini (mmproj); modelul în sine nu mai e', 'md_how': 'Scrie numerele modelelor de mutat în coș (de exemplu 1,3), apoi Enter.'}, 'es': {'md_head': 'Modelos descargados ({n}), cada uno en su línea, primero los que llevan más tiempo sin usarse:', 'md_noask': 'LM Studio no está abierto, así que ahora no tiene ningún modelo cargado.', 'md_loaded': 'CARGADO AHORA: se queda (expúlsalo primero en LM Studio)', 'md_last': 'usado por última vez {d} ({n})', 'md_today': 'hoy', 'md_days': 'hace {n} días', 'md_unknown': 'último uso desconocido', 'md_empty': 'carpeta vacía: ningún archivo de modelo dentro', 'md_helper': 'solo queda el archivo auxiliar para imágenes (mmproj); el modelo ya no está', 'md_how': 'Escribe los números de los modelos que van a la papelera (por ejemplo 1,3) y Enter.'}, 'it': {'md_head': 'Modelli scaricati ({n}), ognuno sulla sua riga, prima quelli inutilizzati da più tempo:', 'md_noask': 'LM Studio non è aperto, quindi ora non ha nessun modello caricato.', 'md_loaded': 'CARICATO ORA: resta (espellilo prima in LM Studio)', 'md_last': "usato l'ultima volta {d} ({n})", 'md_today': 'oggi', 'md_days': '{n} giorni fa', 'md_unknown': 'ultimo uso sconosciuto', 'md_empty': 'cartella vuota: nessun file di modello', 'md_helper': "resta solo il file di supporto per le immagini (mmproj); il modello non c'è più", 'md_how': 'Scrivi i numeri dei modelli da spostare nel cestino (per esempio 1,3), poi Invio.'}, 'fr': {'md_head': "Modèles téléchargés ({n}), un par ligne, les moins utilisés depuis longtemps d'abord :", 'md_noask': "LM Studio n'est pas ouvert, donc aucun modèle n'y est chargé maintenant.", 'md_loaded': "CHARGÉ MAINTENANT : reste (éjectez-le d'abord dans LM Studio)", 'md_last': 'utilisé pour la dernière fois {d} ({n})', 'md_today': "aujourd'hui", 'md_days': 'il y a {n} jours', 'md_unknown': 'dernière utilisation inconnue', 'md_empty': 'dossier vide : aucun fichier de modèle', 'md_helper': "seul le fichier d'aide pour les images (mmproj) reste ; le modèle lui-même n'est plus là", 'md_how': 'Tapez les numéros des modèles à mettre à la corbeille (par exemple 1,3), puis Entrée.'}, 'de': {'md_head': 'Heruntergeladene Modelle ({n}), jedes in seiner Zeile, die am längsten unbenutzten zuerst:', 'md_noask': 'LM Studio läuft nicht, also ist darin gerade kein Modell geladen.', 'md_loaded': 'JETZT GELADEN: bleibt (zuerst in LM Studio auswerfen)', 'md_last': 'zuletzt benutzt {d} ({n})', 'md_today': 'heute', 'md_days': 'vor {n} Tagen', 'md_unknown': 'letzte Nutzung unbekannt', 'md_empty': 'leerer Ordner: keine Modelldatei darin', 'md_helper': 'nur die Hilfsdatei für Bilder (mmproj) ist übrig; das Modell selbst ist weg', 'md_how': 'Gib die Nummern der Modelle ein, die in den Papierkorb sollen (zum Beispiel 1,3), dann Enter.'}, 'pt': {'md_head': 'Modelos baixados ({n}), cada um na sua linha, primeiro os que estão há mais tempo sem uso:', 'md_noask': 'O LM Studio não está aberto, então agora não há nenhum modelo carregado nele.', 'md_loaded': 'CARREGADO AGORA: fica (ejete-o primeiro no LM Studio)', 'md_last': 'usado pela última vez {d} ({n})', 'md_today': 'hoje', 'md_days': 'há {n} dias', 'md_unknown': 'último uso desconhecido', 'md_empty': 'pasta vazia: nenhum arquivo de modelo', 'md_helper': 'só sobrou o arquivo auxiliar para imagens (mmproj); o modelo em si não está mais', 'md_how': 'Digite os números dos modelos que vão para a lixeira (por exemplo 1,3) e Enter.'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'md_last': 'last loaded in LM Studio {d} ({n})', 'md_never': 'LM Studio has no record of ever loading it', 'md_unknown': 'when it was last used: its program keeps no record the cleaner can read'}, 'ro': {'md_last': 'încărcat ultima dată în LM Studio {d} ({n})', 'md_never': 'LM Studio nu are nicio înregistrare că l-a încărcat vreodată', 'md_unknown': 'când a fost folosit: programul lui nu ține o evidență pe care s-o pot citi'}, 'es': {'md_last': 'cargado por última vez en LM Studio {d} ({n})', 'md_never': 'LM Studio no tiene constancia de haberlo cargado nunca', 'md_unknown': 'cuándo se usó: su programa no guarda un registro que pueda leer'}, 'it': {'md_last': "caricato l'ultima volta in LM Studio {d} ({n})", 'md_never': 'LM Studio non ha traccia di averlo mai caricato', 'md_unknown': 'quando è stato usato: il suo programma non tiene un registro che io possa leggere'}, 'fr': {'md_last': 'chargé pour la dernière fois dans LM Studio {d} ({n})', 'md_never': "LM Studio n'a aucune trace de l'avoir jamais chargé", 'md_unknown': 'quand il a été utilisé : son programme ne garde pas de registre lisible'}, 'de': {'md_last': 'zuletzt in LM Studio geladen {d} ({n})', 'md_never': 'LM Studio hat keinen Eintrag, dass es je geladen wurde', 'md_unknown': 'wann zuletzt benutzt: sein Programm führt keinen lesbaren Eintrag'}, 'pt': {'md_last': 'carregado pela última vez no LM Studio {d} ({n})', 'md_never': 'O LM Studio não tem registro de tê-lo carregado alguma vez', 'md_unknown': 'quando foi usado: o programa dele não guarda um registro que eu possa ler'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'md_today': 'within the last 24 hours', 'md_day1': '1 day ago'}, 'ro': {'md_today': 'în ultimele 24 de ore', 'md_day1': 'acum o zi'}, 'es': {'md_today': 'en las últimas 24 horas', 'md_day1': 'hace 1 día'}, 'it': {'md_today': 'nelle ultime 24 ore', 'md_day1': '1 giorno fa'}, 'fr': {'md_today': 'dans les dernières 24 heures', 'md_day1': 'il y a 1 jour'}, 'de': {'md_today': 'in den letzten 24 Stunden', 'md_day1': 'vor 1 Tag'}, 'pt': {'md_today': 'nas últimas 24 horas', 'md_day1': 'há 1 dia'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'r_pip': 'a launcher that pip made for a Python package; moving it would break that package (remove the package with pip uninstall)', 'rm_web_site': 'what the website {x} saved in the browser when you visited it'}, 'ro': {'r_pip': 'un lansator făcut de pip pentru un pachet Python; dacă îl muți, strici pachetul (scoate pachetul cu pip uninstall)', 'rm_web_site': 'ce a salvat site-ul {x} în browser când l-ai vizitat'}, 'es': {'r_pip': 'un lanzador que pip creó para un paquete de Python; moverlo rompería ese paquete (quita el paquete con pip uninstall)', 'rm_web_site': 'lo que el sitio {x} guardó en el navegador cuando lo visitaste'}, 'it': {'r_pip': 'un avviatore creato da pip per un pacchetto Python; spostarlo romperebbe il pacchetto (rimuovi il pacchetto con pip uninstall)', 'rm_web_site': "ciò che il sito {x} ha salvato nel browser quando l'hai visitato"}, 'fr': {'r_pip': 'un lanceur créé par pip pour un paquet Python ; le déplacer casserait ce paquet (retirez le paquet avec pip uninstall)', 'rm_web_site': 'ce que le site {x} a enregistré dans le navigateur lors de votre visite'}, 'de': {'r_pip': 'ein Starter, den pip für ein Python-Paket angelegt hat; ihn zu verschieben würde das Paket kaputt machen (entferne das Paket mit pip uninstall)', 'rm_web_site': 'was die Website {x} beim Besuch im Browser gespeichert hat'}, 'pt': {'r_pip': 'um lançador que o pip criou para um pacote Python; movê-lo quebraria esse pacote (remova o pacote com pip uninstall)', 'rm_web_site': 'o que o site {x} salvou no navegador quando você o visitou'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'rm_empty': 'Nothing to do for {x}: no uninstall command, nothing to move, no registry key. What stays, and why:', 'rm_need_admin': 'A Windows app package is removed for every account only as administrator: start the cleaner as administrator and choose 4 again.'}, 'ro': {'rm_empty': 'Nu e nimic de făcut pentru {x}: nicio comandă de dezinstalare, nimic de mutat, nicio cheie din registru. Ce rămâne și de ce:', 'rm_need_admin': 'Un pachet de aplicație Windows se scoate pentru toate conturile doar ca administrator: pornește cleanerul ca administrator și alege iar 4.'}, 'es': {'rm_empty': 'No hay nada que hacer con {x}: ninguna orden de desinstalación, nada que mover, ninguna clave. Lo que se queda y por qué:', 'rm_need_admin': 'Un paquete de aplicación de Windows se quita para todas las cuentas solo como administrador: abre el limpiador como administrador y elige 4 otra vez.'}, 'it': {'rm_empty': 'Niente da fare per {x}: nessun comando di disinstallazione, niente da spostare, nessuna chiave. Cosa resta e perché:', 'rm_need_admin': 'Un pacchetto di app di Windows si rimuove per tutti gli account solo da amministratore: avvia il pulitore come amministratore e scegli di nuovo 4.'}, 'fr': {'rm_empty': 'Rien à faire pour {x} : aucune commande de désinstallation, rien à déplacer, aucune clé. Ce qui reste, et pourquoi :', 'rm_need_admin': "Un paquet d'application Windows ne se retire pour tous les comptes qu'en administrateur : lancez le nettoyeur en administrateur et choisissez 4 à nouveau."}, 'de': {'rm_empty': 'Für {x} gibt es nichts zu tun: kein Deinstallationsbefehl, nichts zu verschieben, kein Registry-Schlüssel. Was bleibt, und warum:', 'rm_need_admin': 'Ein Windows-App-Paket wird nur als Administrator für alle Konten entfernt: starte den Reiniger als Administrator und wähle wieder 4.'}, 'pt': {'rm_empty': 'Não há nada a fazer com {x}: nenhum comando de desinstalação, nada a mover, nenhuma chave. O que fica, e por quê:', 'rm_need_admin': 'Um pacote de app do Windows só é removido para todas as contas como administrador: abra o limpador como administrador e escolha 4 de novo.'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'m8': 'AI check', 'd8': 'read only: every AI trace from Windows and the browsers, what it is, its status, where it is', 'fx_head': 'AI CHECK (read only: nothing is moved, switched or changed)', 'fx_sum': 'Found {n} traces in {k} areas: {a} present or on, {o} switched off, {i} for information only.', 'fx_none': 'This check found no AI trace.', 'fx_t_active': 'PRESENT', 'fx_t_off': 'OFF', 'fx_t_info': 'INFO', 'fx_w_status': 'status', 'fx_w_where': 'where', 'fx_w_how': 'what to do', 'fx_list': 'Every line is also in {f}', 'fx_a_store': 'Windows app packages (Microsoft Store and Windows Update)', 'fx_a_data': 'Data that Windows apps keep in your account', 'fx_a_feature': 'Windows features', 'fx_a_svc': 'Windows services', 'fx_a_reg': 'Settings and policies in the registry', 'fx_a_start': 'What starts or opens it (startup, scheduled tasks, shortcuts, command names)', 'fx_a_browser': 'AI inside your browsers', 'fx_p_copilot': "Microsoft Copilot app: Microsoft's AI chat. It comes from the Microsoft Store; Windows Update can install it on its own.", 'fx_p_provider': 'Copilot in Windows link: lets Windows open Copilot (the older Copilot sidebar).', 'fx_p_m365': "Microsoft 365 Copilot app: the former Office app, renamed by Microsoft; Office's AI chat.", 'fx_p_aix': 'Windows AI experience package: used by Recall and Click to Do on Copilot+ PCs.', 'fx_p_coreai': "Windows' built-in AI platform (CoreAI): part of Windows itself, used by Windows' own AI features.", 'fx_p_other': "A Windows app package whose name mentions AI or Copilot; not in this tool's list of known names.", 'fx_noadmin': 'Other accounts, new accounts, the WindowsApps folder and Recall', 'fx_f_recall': 'Recall: Windows takes pictures of your screen every few seconds so you can search them later.', 'fx_svc_fabric': "Windows AI Fabric service: runs Windows' on-device AI.", 'fx_r_avail': "Windows' own note: is Copilot available to you?", 'fx_r_reason': "Windows' own note: why Copilot is off", 'fx_r_turnoff_me': 'Policy for your account: turn off Copilot in Windows (the older sidebar; the newer Copilot app ignores it)', 'fx_r_turnoff_all': 'Policy for every account: turn off Copilot in Windows (the older sidebar; the newer Copilot app ignores it)', 'fx_r_button': 'Copilot button on the taskbar', 'fx_r_recall_snap': 'Policy: Recall saves pictures of your screen', 'fx_r_recall_allow': 'Policy: Recall may be switched on at all', 'fx_r_clicktodo': 'Policy: Click to Do (AI actions on what is on your screen)', 'fx_r_edge_side': 'Edge policy: the sidebar with the Copilot button', 'fx_r_edge_page': 'Edge policy: Copilot may read the page you are on', 'fx_r_edge_icon': 'Edge policy: the Microsoft 365 Copilot chat icon', 'fx_l_run': 'Starts with Windows', 'fx_l_task': 'Scheduled task', 'fx_l_github': "Shortcut to GitHub Copilot: GitHub's coding assistant, a different product from Microsoft Copilot.", 'fx_l_ms': 'Shortcut to Microsoft Copilot', 'fx_l_alias': 'Command name that opens the Copilot app', 'fx_b_nano': "Gemini Nano in {b_}: Google's generative AI model (writes and summarizes text). The browser downloads it on its own.", 'fx_b_phi': "Phi in {b_}: Microsoft's generative AI model (writes and summarizes text). The browser downloads it on its own.", 'fx_b_store': '{b_}: small prediction models (sorting pages, scam warnings, form suggestions). Not a chat AI.', 'fx_b_suggest': '{b_}: address-bar model that guesses what you are typing.', 'fx_b_lang': '{b_}: language detector that tells which language a page is in, for translation.', 'fx_b_translate': '{b_}: translation that runs on your computer.', 'fx_b_speech': '{b_}: speech recognition (live captions, voice typing).', 'fx_b_screenai': '{b_}: screen AI that reads text in pictures and PDFs.', 'fx_b_manifest': '{b_}: the list of which models it downloaded.', 'fx_b_autofill': '{b_}: AI form-fill model that guesses what to type into forms.', 'fx_b_unknown': "{b_}: a folder whose name says model; not in this tool's list of known names.", 'fx_f_pref': 'Firefox AI setting', 'fx_f_models': "Firefox's AI model files (database {db})", 'fx_s_you': 'installed for your account ({n}, version {v})', 'fx_s_system': 'part of Windows itself ({n}, version {v}); it cannot be uninstalled', 'fx_s_staged': "account {u}: downloaded and waiting; Windows installs it at that account's next sign-in ({n} {v})", 'fx_s_other_acc': 'account {u}: {st} ({n} {v})', 'fx_s_prov': 'provisioned: Windows installs it in every new account ({n} {v})', 'fx_s_folder': 'its files are in the WindowsApps folder ({n})', 'fx_s_orphan': 'left behind: the app is gone from your account, its data stayed ({n})', 'fx_s_appdata': "the app's own data; the app is installed ({n})", 'fx_s_noadmin': 'not checked: only an administrator may look', 'fx_s_autostart': 'starts every time you sign in', 'fx_s_shortcut': 'a shortcut in the Start menu', 'fx_s_alias': 'a command name in your account', 'fx_s_gen': 'a generative AI model on your disk', 'fx_s_small': 'on your disk', 'fx_v_no': 'no', 'fx_v_yes': 'yes', 'fx_v_off': 'off', 'fx_v_on': 'on', 'fx_v_hidden': 'hidden', 'fx_v_shown': 'shown', 'fx_v_unset': "not set: the program's own default applies", 'fx_v_raw': '= {v}', 'fx_v_auto': 'starts automatically (now: {run})', 'fx_v_manual': 'starts when something asks for it (now: {run})', 'fx_v_disabled': 'disabled (now: {run})', 'fx_v_boot': 'starts with Windows itself (now: {run})', 'fx_h_info': 'information only', 'fx_h_choice4': 'choice 4 removes it (as administrator: for every account and for new accounts too)', 'fx_h_windows': 'part of Windows: it stays; a policy switches it off', 'fx_h_left': 'the app is gone and this folder only holds what it saved; this check moves nothing', 'fx_h_feature': "switched in 'Turn Windows features on or off' (Recall), as administrator", 'fx_h_admin': 'start the cleaner as administrator and choose 8 again to see these', 'fx_h_startup': 'Task Manager > Startup apps, or Task Scheduler, switches it off', 'fx_h_browser': 'do not move it while the browser is open; the browser downloads it again unless its AI features are off in its settings'}, 'ro': {'m8': 'Verificare AI', 'd8': 'doar citește: fiecare urmă de AI din Windows și din browsere, ce este, în ce stare e, unde e', 'fx_head': 'VERIFICARE AI (doar citește: nu mută, nu oprește și nu schimbă nimic)', 'fx_sum': 'Am găsit {n} urme în {k} zone: {a} prezente sau pornite, {o} oprite, {i} doar informative.', 'fx_none': 'Verificarea nu a găsit nicio urmă de AI.', 'fx_t_active': 'PREZENT', 'fx_t_off': 'OPRIT', 'fx_t_info': 'INFO', 'fx_w_status': 'stare', 'fx_w_where': 'unde', 'fx_w_how': 'ce faci', 'fx_list': 'Fiecare rând e și în {f}', 'fx_a_store': 'Pachete de aplicații Windows (Microsoft Store și Windows Update)', 'fx_a_data': 'Date pe care aplicațiile Windows le țin în contul tău', 'fx_a_feature': 'Funcții Windows', 'fx_a_svc': 'Servicii Windows', 'fx_a_reg': 'Setări și politici din registru', 'fx_a_start': 'Ce îl pornește sau îl deschide (pornire, sarcini programate, scurtături, nume de comenzi)', 'fx_a_browser': 'AI în browserele tale', 'fx_p_copilot': 'Aplicația Microsoft Copilot: chatul AI al Microsoft. Vine din Microsoft Store; Windows Update o poate instala singur.', 'fx_p_provider': 'Legătura Copilot în Windows: îi permite lui Windows să deschidă Copilot (bara laterală Copilot mai veche).', 'fx_p_m365': 'Aplicația Microsoft 365 Copilot: fosta aplicație Office, redenumită de Microsoft; chatul AI din Office.', 'fx_p_aix': 'Pachetul de experiență AI din Windows: folosit de Recall și Click to Do pe PC-urile Copilot+.', 'fx_p_coreai': 'Platforma AI încorporată în Windows (CoreAI): parte din Windows, folosită de funcțiile AI ale Windows.', 'fx_p_other': 'Un pachet de aplicație Windows al cărui nume pomenește AI sau Copilot; nu e în lista de nume cunoscute a acestui instrument.', 'fx_noadmin': 'Alte conturi, conturile noi, folderul WindowsApps și Recall', 'fx_f_recall': 'Recall: Windows face poze ecranului la câteva secunde ca să le poți căuta mai târziu.', 'fx_svc_fabric': 'Serviciul Windows AI Fabric: rulează AI-ul Windows pe calculatorul tău.', 'fx_r_avail': 'Nota Windows: îți este disponibil Copilot?', 'fx_r_reason': 'Nota Windows: de ce e oprit Copilot', 'fx_r_turnoff_me': 'Politică pentru contul tău: oprește Copilot în Windows (bara laterală veche; aplicația Copilot nouă o ignoră)', 'fx_r_turnoff_all': 'Politică pentru toate conturile: oprește Copilot în Windows (bara laterală veche; aplicația Copilot nouă o ignoră)', 'fx_r_button': 'Butonul Copilot din bara de activități', 'fx_r_recall_snap': 'Politică: Recall salvează poze ale ecranului', 'fx_r_recall_allow': 'Politică: Recall poate fi pornit deloc', 'fx_r_clicktodo': 'Politică: Click to Do (acțiuni AI pe ce e pe ecran)', 'fx_r_edge_side': 'Politică Edge: bara laterală cu butonul Copilot', 'fx_r_edge_page': 'Politică Edge: Copilot poate citi pagina pe care ești', 'fx_r_edge_icon': 'Politică Edge: pictograma de chat Microsoft 365 Copilot', 'fx_l_run': 'Pornește odată cu Windows', 'fx_l_task': 'Sarcină programată', 'fx_l_github': 'Scurtătură spre GitHub Copilot: asistentul de programare al GitHub, alt produs decât Microsoft Copilot.', 'fx_l_ms': 'Scurtătură spre Microsoft Copilot', 'fx_l_alias': 'Nume de comandă care deschide aplicația Copilot', 'fx_b_nano': 'Gemini Nano în {b_}: modelul AI generativ al Google (scrie și rezumă text). Browserul îl descarcă singur.', 'fx_b_phi': 'Phi în {b_}: modelul AI generativ al Microsoft (scrie și rezumă text). Browserul îl descarcă singur.', 'fx_b_store': '{b_}: modele mici de predicție (sortează pagini, avertismente de înșelătorie, sugestii la formulare). Nu e un chat AI.', 'fx_b_suggest': '{b_}: modelul barei de adrese care ghicește ce tastezi.', 'fx_b_lang': '{b_}: detectorul de limbă care spune în ce limbă e o pagină, pentru traducere.', 'fx_b_translate': '{b_}: traducere care rulează pe calculatorul tău.', 'fx_b_speech': '{b_}: recunoaștere vocală (subtitrări live, dictare).', 'fx_b_screenai': '{b_}: AI de ecran care citește textul din poze și PDF-uri.', 'fx_b_manifest': '{b_}: lista modelelor pe care le-a descărcat.', 'fx_b_autofill': '{b_}: model AI de completare care ghicește ce scrii în formulare.', 'fx_b_unknown': '{b_}: un folder al cărui nume spune model; nu e în lista de nume cunoscute a acestui instrument.', 'fx_f_pref': 'Setare AI din Firefox', 'fx_f_models': 'Fișierele modelelor AI din Firefox (baza de date {db})', 'fx_s_you': 'instalat pentru contul tău ({n}, versiunea {v})', 'fx_s_system': 'parte din Windows ({n}, versiunea {v}); nu se poate dezinstala', 'fx_s_staged': 'contul {u}: descărcat și în așteptare; Windows îl instalează la următoarea conectare a acelui cont ({n} {v})', 'fx_s_other_acc': 'contul {u}: {st} ({n} {v})', 'fx_s_prov': 'pregătit: Windows îl instalează în fiecare cont nou ({n} {v})', 'fx_s_folder': 'fișierele lui sunt în folderul WindowsApps ({n})', 'fx_s_orphan': 'rămas în urmă: aplicația a dispărut din contul tău, datele ei au rămas ({n})', 'fx_s_appdata': 'datele aplicației; aplicația e instalată ({n})', 'fx_s_noadmin': 'neverificat: doar un administrator are voie să se uite', 'fx_s_autostart': 'pornește la fiecare conectare', 'fx_s_shortcut': 'o scurtătură în meniul Start', 'fx_s_alias': 'un nume de comandă în contul tău', 'fx_s_gen': 'un model AI generativ pe discul tău', 'fx_s_small': 'pe discul tău', 'fx_v_no': 'nu', 'fx_v_yes': 'da', 'fx_v_off': 'oprit', 'fx_v_on': 'pornit', 'fx_v_hidden': 'ascuns', 'fx_v_shown': 'afișat', 'fx_v_unset': 'nesetat: se aplică regula programului', 'fx_v_raw': '= {v}', 'fx_v_auto': 'pornește automat (acum: {run})', 'fx_v_manual': 'pornește când îl cere ceva (acum: {run})', 'fx_v_disabled': 'dezactivat (acum: {run})', 'fx_v_boot': 'pornește odată cu Windows (acum: {run})', 'fx_h_info': 'doar informativ', 'fx_h_choice4': 'alegerea 4 îl scoate (ca administrator: pentru toate conturile și pentru conturile noi)', 'fx_h_windows': 'parte din Windows: rămâne; o politică îl oprește', 'fx_h_left': 'aplicația a dispărut și folderul ține doar ce a salvat ea; verificarea nu mută nimic', 'fx_h_feature': 'se schimbă în „Activare sau dezactivare caracteristici Windows” (Recall), ca administrator', 'fx_h_admin': 'pornește cleanerul ca administrator și alege iar 8 ca să le vezi', 'fx_h_startup': 'Managerul de activități > Aplicații de pornire, sau Planificatorul de activități, îl oprește', 'fx_h_browser': 'nu-l muta cât timp browserul e deschis; browserul îl descarcă din nou dacă funcțiile AI nu sunt oprite în setările lui'}, 'es': {'m8': 'Revisión de IA', 'd8': 'solo lee: cada rastro de IA de Windows y de los navegadores, qué es, su estado, dónde está', 'fx_head': 'REVISIÓN DE IA (solo lee: no mueve, apaga ni cambia nada)', 'fx_sum': 'Encontré {n} rastros en {k} áreas: {a} presentes o encendidos, {o} apagados, {i} solo informativos.', 'fx_none': 'La revisión no encontró ningún rastro de IA.', 'fx_t_active': 'PRESENTE', 'fx_t_off': 'APAGADO', 'fx_t_info': 'INFO', 'fx_w_status': 'estado', 'fx_w_where': 'dónde', 'fx_w_how': 'qué hacer', 'fx_list': 'Cada línea está también en {f}', 'fx_a_store': 'Paquetes de apps de Windows (Microsoft Store y Windows Update)', 'fx_a_data': 'Datos que las apps de Windows guardan en tu cuenta', 'fx_a_feature': 'Características de Windows', 'fx_a_svc': 'Servicios de Windows', 'fx_a_reg': 'Ajustes y directivas del registro', 'fx_a_start': 'Lo que lo inicia o lo abre (inicio, tareas programadas, accesos directos, nombres de comando)', 'fx_a_browser': 'IA dentro de tus navegadores', 'fx_p_copilot': 'App Microsoft Copilot: el chat de IA de Microsoft. Viene de Microsoft Store; Windows Update puede instalarla por su cuenta.', 'fx_p_provider': 'Enlace de Copilot en Windows: permite a Windows abrir Copilot (la barra lateral de Copilot antigua).', 'fx_p_m365': 'App Microsoft 365 Copilot: la antigua app de Office, renombrada por Microsoft; el chat de IA de Office.', 'fx_p_aix': 'Paquete de experiencia de IA de Windows: lo usan Recall y Click to Do en los PC Copilot+.', 'fx_p_coreai': 'Plataforma de IA integrada de Windows (CoreAI): parte de Windows, la usan las funciones de IA de Windows.', 'fx_p_other': 'Un paquete de app de Windows cuyo nombre menciona IA o Copilot; no está en la lista de nombres conocidos.', 'fx_noadmin': 'Otras cuentas, cuentas nuevas, la carpeta WindowsApps y Recall', 'fx_f_recall': 'Recall: Windows toma fotos de tu pantalla cada pocos segundos para que puedas buscarlas después.', 'fx_svc_fabric': 'Servicio Windows AI Fabric: ejecuta la IA de Windows en tu equipo.', 'fx_r_avail': 'Nota de Windows: ¿tienes Copilot disponible?', 'fx_r_reason': 'Nota de Windows: por qué Copilot está apagado', 'fx_r_turnoff_me': 'Directiva para tu cuenta: apagar Copilot en Windows (la barra lateral antigua; la app Copilot nueva la ignora)', 'fx_r_turnoff_all': 'Directiva para todas las cuentas: apagar Copilot en Windows (la barra lateral antigua; la app Copilot nueva la ignora)', 'fx_r_button': 'Botón de Copilot en la barra de tareas', 'fx_r_recall_snap': 'Directiva: Recall guarda fotos de tu pantalla', 'fx_r_recall_allow': 'Directiva: Recall se puede encender', 'fx_r_clicktodo': 'Directiva: Click to Do (acciones de IA sobre lo que hay en pantalla)', 'fx_r_edge_side': 'Directiva de Edge: la barra lateral con el botón de Copilot', 'fx_r_edge_page': 'Directiva de Edge: Copilot puede leer la página en la que estás', 'fx_r_edge_icon': 'Directiva de Edge: el icono de chat de Microsoft 365 Copilot', 'fx_l_run': 'Se inicia con Windows', 'fx_l_task': 'Tarea programada', 'fx_l_github': 'Acceso directo a GitHub Copilot: el asistente de programación de GitHub, otro producto distinto de Microsoft Copilot.', 'fx_l_ms': 'Acceso directo a Microsoft Copilot', 'fx_l_alias': 'Nombre de comando que abre la app Copilot', 'fx_b_nano': 'Gemini Nano en {b_}: el modelo de IA generativa de Google (escribe y resume texto). El navegador lo descarga por su cuenta.', 'fx_b_phi': 'Phi en {b_}: el modelo de IA generativa de Microsoft (escribe y resume texto). El navegador lo descarga por su cuenta.', 'fx_b_store': '{b_}: modelos pequeños de predicción (ordenar páginas, avisos de estafa, sugerencias en formularios). No es un chat de IA.', 'fx_b_suggest': '{b_}: modelo de la barra de direcciones que adivina lo que escribes.', 'fx_b_lang': '{b_}: detector de idioma que dice en qué idioma está una página, para traducir.', 'fx_b_translate': '{b_}: traducción que funciona en tu equipo.', 'fx_b_speech': '{b_}: reconocimiento de voz (subtítulos en vivo, dictado).', 'fx_b_screenai': '{b_}: IA de pantalla que lee el texto de imágenes y PDF.', 'fx_b_manifest': '{b_}: la lista de los modelos que descargó.', 'fx_b_autofill': '{b_}: modelo de IA de autorrelleno que adivina qué escribir en formularios.', 'fx_b_unknown': '{b_}: una carpeta cuyo nombre dice model; no está en la lista de nombres conocidos.', 'fx_f_pref': 'Ajuste de IA de Firefox', 'fx_f_models': 'Archivos de modelos de IA de Firefox (base de datos {db})', 'fx_s_you': 'instalado para tu cuenta ({n}, versión {v})', 'fx_s_system': 'parte de Windows ({n}, versión {v}); no se puede desinstalar', 'fx_s_staged': 'cuenta {u}: descargado y en espera; Windows lo instala al próximo inicio de sesión de esa cuenta ({n} {v})', 'fx_s_other_acc': 'cuenta {u}: {st} ({n} {v})', 'fx_s_prov': 'aprovisionado: Windows lo instala en cada cuenta nueva ({n} {v})', 'fx_s_folder': 'sus archivos están en la carpeta WindowsApps ({n})', 'fx_s_orphan': 'quedó atrás: la app ya no está en tu cuenta, sus datos se quedaron ({n})', 'fx_s_appdata': 'los datos de la app; la app está instalada ({n})', 'fx_s_noadmin': 'no revisado: solo un administrador puede mirar', 'fx_s_autostart': 'se inicia cada vez que entras', 'fx_s_shortcut': 'un acceso directo en el menú Inicio', 'fx_s_alias': 'un nombre de comando en tu cuenta', 'fx_s_gen': 'un modelo de IA generativa en tu disco', 'fx_s_small': 'en tu disco', 'fx_v_no': 'no', 'fx_v_yes': 'sí', 'fx_v_off': 'apagado', 'fx_v_on': 'encendido', 'fx_v_hidden': 'oculto', 'fx_v_shown': 'visible', 'fx_v_unset': 'sin definir: se aplica lo que el programa trae por defecto', 'fx_v_raw': '= {v}', 'fx_v_auto': 'se inicia solo (ahora: {run})', 'fx_v_manual': 'se inicia cuando algo lo pide (ahora: {run})', 'fx_v_disabled': 'deshabilitado (ahora: {run})', 'fx_v_boot': 'se inicia con Windows (ahora: {run})', 'fx_h_info': 'solo informativo', 'fx_h_choice4': 'la opción 4 lo quita (como administrador: para todas las cuentas y para las nuevas)', 'fx_h_windows': 'parte de Windows: se queda; una directiva lo apaga', 'fx_h_left': 'la app ya no está y esta carpeta solo guarda lo que ella guardó; la revisión no mueve nada', 'fx_h_feature': "se cambia en 'Activar o desactivar las características de Windows' (Recall), como administrador", 'fx_h_admin': 'abre el limpiador como administrador y elige 8 otra vez para verlos', 'fx_h_startup': 'Administrador de tareas > Aplicaciones de arranque, o el Programador de tareas, lo apaga', 'fx_h_browser': 'no lo muevas con el navegador abierto; el navegador lo vuelve a descargar si sus funciones de IA no están apagadas en sus ajustes'}, 'it': {'m8': 'Controllo IA', 'd8': "solo lettura: ogni traccia di IA di Windows e dei browser, cos'è, il suo stato, dove si trova", 'fx_head': 'CONTROLLO IA (solo lettura: niente viene spostato, spento o cambiato)', 'fx_sum': 'Trovate {n} tracce in {k} aree: {a} presenti o accese, {o} spente, {i} solo informative.', 'fx_none': 'Il controllo non ha trovato tracce di IA.', 'fx_t_active': 'PRESENTE', 'fx_t_off': 'SPENTO', 'fx_t_info': 'INFO', 'fx_w_status': 'stato', 'fx_w_where': 'dove', 'fx_w_how': 'cosa fare', 'fx_list': 'Ogni riga è anche in {f}', 'fx_a_store': 'Pacchetti di app di Windows (Microsoft Store e Windows Update)', 'fx_a_data': 'Dati che le app di Windows tengono nel tuo account', 'fx_a_feature': 'Funzionalità di Windows', 'fx_a_svc': 'Servizi di Windows', 'fx_a_reg': 'Impostazioni e criteri nel registro', 'fx_a_start': 'Cosa lo avvia o lo apre (avvio, attività pianificate, collegamenti, nomi di comando)', 'fx_a_browser': 'IA dentro i tuoi browser', 'fx_p_copilot': 'App Microsoft Copilot: la chat IA di Microsoft. Viene da Microsoft Store; Windows Update può installarla da solo.', 'fx_p_provider': 'Collegamento Copilot in Windows: permette a Windows di aprire Copilot (la vecchia barra laterale di Copilot).', 'fx_p_m365': 'App Microsoft 365 Copilot: la vecchia app Office, rinominata da Microsoft; la chat IA di Office.', 'fx_p_aix': 'Pacchetto esperienza IA di Windows: usato da Recall e Click to Do sui PC Copilot+.', 'fx_p_coreai': 'Piattaforma IA integrata di Windows (CoreAI): parte di Windows, usata dalle funzioni IA di Windows.', 'fx_p_other': "Un pacchetto di app di Windows il cui nome cita IA o Copilot; non è nell'elenco dei nomi noti.", 'fx_noadmin': 'Altri account, account nuovi, la cartella WindowsApps e Recall', 'fx_f_recall': 'Recall: Windows fotografa lo schermo ogni pochi secondi per farti cercare dopo.', 'fx_svc_fabric': "Servizio Windows AI Fabric: esegue l'IA di Windows sul tuo computer.", 'fx_r_avail': 'Nota di Windows: Copilot è disponibile per te?', 'fx_r_reason': 'Nota di Windows: perché Copilot è spento', 'fx_r_turnoff_me': 'Criterio per il tuo account: spegnere Copilot in Windows (la vecchia barra laterale; la nuova app Copilot lo ignora)', 'fx_r_turnoff_all': 'Criterio per tutti gli account: spegnere Copilot in Windows (la vecchia barra laterale; la nuova app Copilot lo ignora)', 'fx_r_button': 'Pulsante Copilot sulla barra delle applicazioni', 'fx_r_recall_snap': 'Criterio: Recall salva foto dello schermo', 'fx_r_recall_allow': 'Criterio: Recall si può accendere', 'fx_r_clicktodo': 'Criterio: Click to Do (azioni IA su ciò che è sullo schermo)', 'fx_r_edge_side': 'Criterio di Edge: la barra laterale con il pulsante Copilot', 'fx_r_edge_page': 'Criterio di Edge: Copilot può leggere la pagina in cui sei', 'fx_r_edge_icon': "Criterio di Edge: l'icona della chat Microsoft 365 Copilot", 'fx_l_run': 'Si avvia con Windows', 'fx_l_task': 'Attività pianificata', 'fx_l_github': "Collegamento a GitHub Copilot: l'assistente di programmazione di GitHub, un prodotto diverso da Microsoft Copilot.", 'fx_l_ms': 'Collegamento a Microsoft Copilot', 'fx_l_alias': "Nome di comando che apre l'app Copilot", 'fx_b_nano': 'Gemini Nano in {b_}: il modello di IA generativa di Google (scrive e riassume testo). Il browser lo scarica da solo.', 'fx_b_phi': 'Phi in {b_}: il modello di IA generativa di Microsoft (scrive e riassume testo). Il browser lo scarica da solo.', 'fx_b_store': '{b_}: piccoli modelli di previsione (ordinare pagine, avvisi di truffa, suggerimenti nei moduli). Non è una chat IA.', 'fx_b_suggest': '{b_}: modello della barra degli indirizzi che indovina cosa stai scrivendo.', 'fx_b_lang': '{b_}: rilevatore di lingua che dice in che lingua è una pagina, per tradurla.', 'fx_b_translate': '{b_}: traduzione che gira sul tuo computer.', 'fx_b_speech': '{b_}: riconoscimento vocale (sottotitoli dal vivo, dettatura).', 'fx_b_screenai': '{b_}: IA dello schermo che legge il testo di immagini e PDF.', 'fx_b_manifest': "{b_}: l'elenco dei modelli che ha scaricato.", 'fx_b_autofill': '{b_}: modello IA di compilazione che indovina cosa scrivere nei moduli.', 'fx_b_unknown': "{b_}: una cartella il cui nome dice model; non è nell'elenco dei nomi noti.", 'fx_f_pref': 'Impostazione IA di Firefox', 'fx_f_models': 'File dei modelli IA di Firefox (database {db})', 'fx_s_you': 'installato per il tuo account ({n}, versione {v})', 'fx_s_system': 'parte di Windows ({n}, versione {v}); non si può disinstallare', 'fx_s_staged': "account {u}: scaricato e in attesa; Windows lo installa al prossimo accesso di quell'account ({n} {v})", 'fx_s_other_acc': 'account {u}: {st} ({n} {v})', 'fx_s_prov': 'predisposto: Windows lo installa in ogni nuovo account ({n} {v})', 'fx_s_folder': 'i suoi file sono nella cartella WindowsApps ({n})', 'fx_s_orphan': "rimasto indietro: l'app non c'è più nel tuo account, i suoi dati sono rimasti ({n})", 'fx_s_appdata': "i dati dell'app; l'app è installata ({n})", 'fx_s_noadmin': 'non controllato: solo un amministratore può guardare', 'fx_s_autostart': 'si avvia a ogni accesso', 'fx_s_shortcut': 'un collegamento nel menu Start', 'fx_s_alias': 'un nome di comando nel tuo account', 'fx_s_gen': 'un modello di IA generativa sul tuo disco', 'fx_s_small': 'sul tuo disco', 'fx_v_no': 'no', 'fx_v_yes': 'sì', 'fx_v_off': 'spento', 'fx_v_on': 'acceso', 'fx_v_hidden': 'nascosto', 'fx_v_shown': 'visibile', 'fx_v_unset': 'non impostato: vale il comportamento predefinito del programma', 'fx_v_raw': '= {v}', 'fx_v_auto': 'si avvia da solo (ora: {run})', 'fx_v_manual': 'si avvia quando qualcosa lo chiede (ora: {run})', 'fx_v_disabled': 'disattivato (ora: {run})', 'fx_v_boot': 'si avvia con Windows (ora: {run})', 'fx_h_info': 'solo informativo', 'fx_h_choice4': 'la scelta 4 lo rimuove (da amministratore: per tutti gli account e per quelli nuovi)', 'fx_h_windows': 'parte di Windows: resta; un criterio lo spegne', 'fx_h_left': "l'app non c'è più e questa cartella tiene solo ciò che ha salvato; il controllo non sposta niente", 'fx_h_feature': "si cambia in 'Attiva o disattiva funzionalità di Windows' (Recall), da amministratore", 'fx_h_admin': 'avvia il pulitore come amministratore e scegli di nuovo 8 per vederli', 'fx_h_startup': "Gestione attività > App di avvio, o l'Utilità di pianificazione, lo spegne", 'fx_h_browser': 'non spostarlo con il browser aperto; il browser lo riscarica se le sue funzioni IA non sono spente nelle impostazioni'}, 'fr': {'m8': 'Contrôle IA', 'd8': "lecture seule : chaque trace d'IA de Windows et des navigateurs, ce que c'est, son état, où elle est", 'fx_head': "CONTRÔLE IA (lecture seule : rien n'est déplacé, éteint ou modifié)", 'fx_sum': '{n} traces trouvées dans {k} zones : {a} présentes ou allumées, {o} éteintes, {i} pour information.', 'fx_none': "Le contrôle n'a trouvé aucune trace d'IA.", 'fx_t_active': 'PRÉSENT', 'fx_t_off': 'ÉTEINT', 'fx_t_info': 'INFO', 'fx_w_status': 'état', 'fx_w_where': 'où', 'fx_w_how': 'que faire', 'fx_list': 'Chaque ligne est aussi dans {f}', 'fx_a_store': "Paquets d'applications Windows (Microsoft Store et Windows Update)", 'fx_a_data': 'Données que les applications Windows gardent dans votre compte', 'fx_a_feature': 'Fonctionnalités Windows', 'fx_a_svc': 'Services Windows', 'fx_a_reg': 'Réglages et stratégies du registre', 'fx_a_start': "Ce qui le lance ou l'ouvre (démarrage, tâches planifiées, raccourcis, noms de commande)", 'fx_a_browser': "L'IA dans vos navigateurs", 'fx_p_copilot': "Application Microsoft Copilot : le chat IA de Microsoft. Elle vient du Microsoft Store ; Windows Update peut l'installer tout seul.", 'fx_p_provider': "Lien Copilot dans Windows : permet à Windows d'ouvrir Copilot (l'ancienne barre latérale Copilot).", 'fx_p_m365': "Application Microsoft 365 Copilot : l'ancienne application Office, renommée par Microsoft ; le chat IA d'Office.", 'fx_p_aix': "Paquet d'expérience IA de Windows : utilisé par Recall et Click to Do sur les PC Copilot+.", 'fx_p_coreai': 'Plateforme IA intégrée de Windows (CoreAI) : partie de Windows, utilisée par les fonctions IA de Windows.', 'fx_p_other': "Un paquet d'application Windows dont le nom cite IA ou Copilot ; absent de la liste des noms connus.", 'fx_noadmin': 'Autres comptes, nouveaux comptes, le dossier WindowsApps et Recall', 'fx_f_recall': 'Recall : Windows photographie votre écran toutes les quelques secondes pour que vous puissiez chercher plus tard.', 'fx_svc_fabric': "Service Windows AI Fabric : fait tourner l'IA de Windows sur votre ordinateur.", 'fx_r_avail': 'Note de Windows : Copilot vous est-il disponible ?', 'fx_r_reason': 'Note de Windows : pourquoi Copilot est éteint', 'fx_r_turnoff_me': "Stratégie pour votre compte : éteindre Copilot dans Windows (l'ancienne barre latérale ; la nouvelle application Copilot l'ignore)", 'fx_r_turnoff_all': "Stratégie pour tous les comptes : éteindre Copilot dans Windows (l'ancienne barre latérale ; la nouvelle application Copilot l'ignore)", 'fx_r_button': 'Bouton Copilot dans la barre des tâches', 'fx_r_recall_snap': 'Stratégie : Recall enregistre des photos de votre écran', 'fx_r_recall_allow': 'Stratégie : Recall peut être allumé', 'fx_r_clicktodo': "Stratégie : Click to Do (actions IA sur ce qui est à l'écran)", 'fx_r_edge_side': 'Stratégie Edge : la barre latérale avec le bouton Copilot', 'fx_r_edge_page': 'Stratégie Edge : Copilot peut lire la page où vous êtes', 'fx_r_edge_icon': "Stratégie Edge : l'icône de chat Microsoft 365 Copilot", 'fx_l_run': 'Démarre avec Windows', 'fx_l_task': 'Tâche planifiée', 'fx_l_github': "Raccourci vers GitHub Copilot : l'assistant de programmation de GitHub, un autre produit que Microsoft Copilot.", 'fx_l_ms': 'Raccourci vers Microsoft Copilot', 'fx_l_alias': "Nom de commande qui ouvre l'application Copilot", 'fx_b_nano': "Gemini Nano dans {b_} : le modèle d'IA générative de Google (écrit et résume du texte). Le navigateur le télécharge tout seul.", 'fx_b_phi': "Phi dans {b_} : le modèle d'IA générative de Microsoft (écrit et résume du texte). Le navigateur le télécharge tout seul.", 'fx_b_store': "{b_} : petits modèles de prédiction (classer les pages, alertes d'arnaque, suggestions de formulaire). Pas un chat IA.", 'fx_b_suggest': "{b_} : modèle de la barre d'adresse qui devine ce que vous tapez.", 'fx_b_lang': '{b_} : détecteur de langue qui dit en quelle langue est une page, pour la traduction.', 'fx_b_translate': '{b_} : traduction qui tourne sur votre ordinateur.', 'fx_b_speech': '{b_} : reconnaissance vocale (sous-titres en direct, dictée).', 'fx_b_screenai': "{b_} : IA d'écran qui lit le texte des images et des PDF.", 'fx_b_manifest': "{b_} : la liste des modèles qu'il a téléchargés.", 'fx_b_autofill': '{b_} : modèle IA de remplissage qui devine quoi écrire dans les formulaires.', 'fx_b_unknown': '{b_} : un dossier dont le nom dit model ; absent de la liste des noms connus.', 'fx_f_pref': 'Réglage IA de Firefox', 'fx_f_models': 'Fichiers des modèles IA de Firefox (base de données {db})', 'fx_s_you': 'installé pour votre compte ({n}, version {v})', 'fx_s_system': 'partie de Windows ({n}, version {v}) ; ne peut pas être désinstallé', 'fx_s_staged': "compte {u} : téléchargé et en attente ; Windows l'installe à la prochaine connexion de ce compte ({n} {v})", 'fx_s_other_acc': 'compte {u} : {st} ({n} {v})', 'fx_s_prov': "provisionné : Windows l'installe dans chaque nouveau compte ({n} {v})", 'fx_s_folder': 'ses fichiers sont dans le dossier WindowsApps ({n})', 'fx_s_orphan': "laissé derrière : l'application a quitté votre compte, ses données sont restées ({n})", 'fx_s_appdata': "les données de l'application ; l'application est installée ({n})", 'fx_s_noadmin': 'non vérifié : seul un administrateur peut regarder', 'fx_s_autostart': 'démarre à chaque connexion', 'fx_s_shortcut': 'un raccourci dans le menu Démarrer', 'fx_s_alias': 'un nom de commande dans votre compte', 'fx_s_gen': "un modèle d'IA générative sur votre disque", 'fx_s_small': 'sur votre disque', 'fx_v_no': 'non', 'fx_v_yes': 'oui', 'fx_v_off': 'éteint', 'fx_v_on': 'allumé', 'fx_v_hidden': 'masqué', 'fx_v_shown': 'affiché', 'fx_v_unset': "non défini : le réglage par défaut du programme s'applique", 'fx_v_raw': '= {v}', 'fx_v_auto': 'démarre automatiquement (maintenant : {run})', 'fx_v_manual': 'démarre quand quelque chose le demande (maintenant : {run})', 'fx_v_disabled': 'désactivé (maintenant : {run})', 'fx_v_boot': 'démarre avec Windows (maintenant : {run})', 'fx_h_info': 'pour information', 'fx_h_choice4': 'le choix 4 le retire (en administrateur : pour tous les comptes et les nouveaux comptes)', 'fx_h_windows': "partie de Windows : il reste ; une stratégie l'éteint", 'fx_h_left': "l'application est partie et ce dossier ne garde que ce qu'elle a enregistré ; le contrôle ne déplace rien", 'fx_h_feature': 'se change dans « Activer ou désactiver des fonctionnalités Windows » (Recall), en administrateur', 'fx_h_admin': 'lancez le nettoyeur en administrateur et choisissez 8 à nouveau pour les voir', 'fx_h_startup': "Gestionnaire des tâches > Applications de démarrage, ou le Planificateur de tâches, l'éteint", 'fx_h_browser': 'ne le déplacez pas navigateur ouvert ; le navigateur le retélécharge si ses fonctions IA ne sont pas éteintes dans ses réglages'}, 'de': {'m8': 'KI-Prüfung', 'd8': 'nur lesen: jede KI-Spur von Windows und den Browsern, was sie ist, ihr Zustand, wo sie liegt', 'fx_head': 'KI-PRÜFUNG (nur lesen: nichts wird verschoben, ausgeschaltet oder geändert)', 'fx_sum': '{n} Spuren in {k} Bereichen gefunden: {a} vorhanden oder an, {o} aus, {i} nur zur Information.', 'fx_none': 'Die Prüfung hat keine KI-Spur gefunden.', 'fx_t_active': 'DA', 'fx_t_off': 'AUS', 'fx_t_info': 'INFO', 'fx_w_status': 'Zustand', 'fx_w_where': 'wo', 'fx_w_how': 'was tun', 'fx_list': 'Jede Zeile steht auch in {f}', 'fx_a_store': 'Windows-App-Pakete (Microsoft Store und Windows Update)', 'fx_a_data': 'Daten, die Windows-Apps in deinem Konto behalten', 'fx_a_feature': 'Windows-Funktionen', 'fx_a_svc': 'Windows-Dienste', 'fx_a_reg': 'Einstellungen und Richtlinien in der Registry', 'fx_a_start': 'Was es startet oder öffnet (Autostart, geplante Aufgaben, Verknüpfungen, Befehlsnamen)', 'fx_a_browser': 'KI in deinen Browsern', 'fx_p_copilot': 'Microsoft-Copilot-App: Microsofts KI-Chat. Sie kommt aus dem Microsoft Store; Windows Update kann sie selbst installieren.', 'fx_p_provider': 'Copilot-in-Windows-Verbindung: lässt Windows Copilot öffnen (die ältere Copilot-Seitenleiste).', 'fx_p_m365': 'Microsoft-365-Copilot-App: die frühere Office-App, von Microsoft umbenannt; der KI-Chat von Office.', 'fx_p_aix': 'Windows-KI-Erlebnispaket: wird von Recall und Click to Do auf Copilot+-PCs benutzt.', 'fx_p_coreai': "Eingebaute KI-Plattform von Windows (CoreAI): Teil von Windows, von Windows' eigenen KI-Funktionen benutzt.", 'fx_p_other': 'Ein Windows-App-Paket, dessen Name KI oder Copilot nennt; nicht in der Liste bekannter Namen.', 'fx_noadmin': 'Andere Konten, neue Konten, der Ordner WindowsApps und Recall', 'fx_f_recall': 'Recall: Windows fotografiert alle paar Sekunden deinen Bildschirm, damit du später darin suchen kannst.', 'fx_svc_fabric': 'Dienst Windows AI Fabric: führt die KI von Windows auf deinem Computer aus.', 'fx_r_avail': 'Notiz von Windows: ist Copilot für dich verfügbar?', 'fx_r_reason': 'Notiz von Windows: warum Copilot aus ist', 'fx_r_turnoff_me': 'Richtlinie für dein Konto: Copilot in Windows ausschalten (die ältere Seitenleiste; die neuere Copilot-App ignoriert sie)', 'fx_r_turnoff_all': 'Richtlinie für alle Konten: Copilot in Windows ausschalten (die ältere Seitenleiste; die neuere Copilot-App ignoriert sie)', 'fx_r_button': 'Copilot-Schaltfläche in der Taskleiste', 'fx_r_recall_snap': 'Richtlinie: Recall speichert Bilder deines Bildschirms', 'fx_r_recall_allow': 'Richtlinie: Recall darf überhaupt eingeschaltet werden', 'fx_r_clicktodo': 'Richtlinie: Click to Do (KI-Aktionen auf dem, was auf dem Bildschirm ist)', 'fx_r_edge_side': 'Edge-Richtlinie: die Seitenleiste mit der Copilot-Schaltfläche', 'fx_r_edge_page': 'Edge-Richtlinie: Copilot darf die Seite lesen, auf der du bist', 'fx_r_edge_icon': 'Edge-Richtlinie: das Chat-Symbol von Microsoft 365 Copilot', 'fx_l_run': 'Startet mit Windows', 'fx_l_task': 'Geplante Aufgabe', 'fx_l_github': 'Verknüpfung zu GitHub Copilot: GitHubs Programmierhilfe, ein anderes Produkt als Microsoft Copilot.', 'fx_l_ms': 'Verknüpfung zu Microsoft Copilot', 'fx_l_alias': 'Befehlsname, der die Copilot-App öffnet', 'fx_b_nano': 'Gemini Nano in {b_}: Googles generatives KI-Modell (schreibt und fasst Text zusammen). Der Browser lädt es selbst herunter.', 'fx_b_phi': 'Phi in {b_}: Microsofts generatives KI-Modell (schreibt und fasst Text zusammen). Der Browser lädt es selbst herunter.', 'fx_b_store': '{b_}: kleine Vorhersagemodelle (Seiten einordnen, Betrugswarnungen, Formularvorschläge). Kein KI-Chat.', 'fx_b_suggest': '{b_}: Adressleisten-Modell, das errät, was du tippst.', 'fx_b_lang': '{b_}: Spracherkennung, die sagt, in welcher Sprache eine Seite ist, für die Übersetzung.', 'fx_b_translate': '{b_}: Übersetzung, die auf deinem Computer läuft.', 'fx_b_speech': '{b_}: Spracherkennung (Live-Untertitel, Diktieren).', 'fx_b_screenai': '{b_}: Bildschirm-KI, die Text in Bildern und PDFs liest.', 'fx_b_manifest': '{b_}: die Liste der Modelle, die er heruntergeladen hat.', 'fx_b_autofill': '{b_}: KI-Ausfüllmodell, das errät, was in Formulare kommt.', 'fx_b_unknown': '{b_}: ein Ordner, dessen Name model sagt; nicht in der Liste bekannter Namen.', 'fx_f_pref': 'KI-Einstellung von Firefox', 'fx_f_models': 'KI-Modelldateien von Firefox (Datenbank {db})', 'fx_s_you': 'für dein Konto installiert ({n}, Version {v})', 'fx_s_system': 'Teil von Windows ({n}, Version {v}); kann nicht deinstalliert werden', 'fx_s_staged': 'Konto {u}: heruntergeladen und wartend; Windows installiert es bei der nächsten Anmeldung dieses Kontos ({n} {v})', 'fx_s_other_acc': 'Konto {u}: {st} ({n} {v})', 'fx_s_prov': 'bereitgestellt: Windows installiert es in jedem neuen Konto ({n} {v})', 'fx_s_folder': 'seine Dateien liegen im Ordner WindowsApps ({n})', 'fx_s_orphan': 'zurückgeblieben: die App ist aus deinem Konto weg, ihre Daten sind geblieben ({n})', 'fx_s_appdata': 'die Daten der App; die App ist installiert ({n})', 'fx_s_noadmin': 'nicht geprüft: nur ein Administrator darf nachsehen', 'fx_s_autostart': 'startet bei jeder Anmeldung', 'fx_s_shortcut': 'eine Verknüpfung im Startmenü', 'fx_s_alias': 'ein Befehlsname in deinem Konto', 'fx_s_gen': 'ein generatives KI-Modell auf deiner Festplatte', 'fx_s_small': 'auf deiner Festplatte', 'fx_v_no': 'nein', 'fx_v_yes': 'ja', 'fx_v_off': 'aus', 'fx_v_on': 'an', 'fx_v_hidden': 'ausgeblendet', 'fx_v_shown': 'angezeigt', 'fx_v_unset': 'nicht gesetzt: es gilt die Voreinstellung des Programms', 'fx_v_raw': '= {v}', 'fx_v_auto': 'startet automatisch (jetzt: {run})', 'fx_v_manual': 'startet, wenn etwas ihn braucht (jetzt: {run})', 'fx_v_disabled': 'deaktiviert (jetzt: {run})', 'fx_v_boot': 'startet mit Windows (jetzt: {run})', 'fx_h_info': 'nur zur Information', 'fx_h_choice4': 'Wahl 4 entfernt es (als Administrator: für alle Konten und für neue Konten)', 'fx_h_windows': 'Teil von Windows: bleibt; eine Richtlinie schaltet es aus', 'fx_h_left': 'die App ist weg und dieser Ordner hält nur, was sie gespeichert hat; die Prüfung verschiebt nichts', 'fx_h_feature': 'wird in „Windows-Features aktivieren oder deaktivieren“ (Recall) geändert, als Administrator', 'fx_h_admin': 'starte den Reiniger als Administrator und wähle wieder 8, um sie zu sehen', 'fx_h_startup': 'Task-Manager > Autostart-Apps, oder die Aufgabenplanung, schaltet es aus', 'fx_h_browser': 'nicht verschieben, solange der Browser offen ist; der Browser lädt es wieder herunter, wenn seine KI-Funktionen nicht in den Einstellungen aus sind'}, 'pt': {'m8': 'Verificação de IA', 'd8': 'só lê: cada rastro de IA do Windows e dos navegadores, o que é, seu estado, onde está', 'fx_head': 'VERIFICAÇÃO DE IA (só lê: nada é movido, desligado ou mudado)', 'fx_sum': 'Encontrei {n} rastros em {k} áreas: {a} presentes ou ligados, {o} desligados, {i} só informativos.', 'fx_none': 'A verificação não encontrou rastro de IA.', 'fx_t_active': 'PRESENTE', 'fx_t_off': 'DESLIGADO', 'fx_t_info': 'INFO', 'fx_w_status': 'estado', 'fx_w_where': 'onde', 'fx_w_how': 'o que fazer', 'fx_list': 'Cada linha está também em {f}', 'fx_a_store': 'Pacotes de apps do Windows (Microsoft Store e Windows Update)', 'fx_a_data': 'Dados que os apps do Windows guardam na sua conta', 'fx_a_feature': 'Recursos do Windows', 'fx_a_svc': 'Serviços do Windows', 'fx_a_reg': 'Configurações e políticas no registro', 'fx_a_start': 'O que o inicia ou abre (inicialização, tarefas agendadas, atalhos, nomes de comando)', 'fx_a_browser': 'IA dentro dos seus navegadores', 'fx_p_copilot': 'App Microsoft Copilot: o chat de IA da Microsoft. Vem da Microsoft Store; o Windows Update pode instalá-lo sozinho.', 'fx_p_provider': 'Ligação do Copilot no Windows: deixa o Windows abrir o Copilot (a barra lateral antiga do Copilot).', 'fx_p_m365': 'App Microsoft 365 Copilot: o antigo app do Office, renomeado pela Microsoft; o chat de IA do Office.', 'fx_p_aix': 'Pacote de experiência de IA do Windows: usado pelo Recall e pelo Click to Do nos PCs Copilot+.', 'fx_p_coreai': 'Plataforma de IA embutida no Windows (CoreAI): parte do Windows, usada pelos recursos de IA do Windows.', 'fx_p_other': 'Um pacote de app do Windows cujo nome cita IA ou Copilot; não está na lista de nomes conhecidos.', 'fx_noadmin': 'Outras contas, contas novas, a pasta WindowsApps e o Recall', 'fx_f_recall': 'Recall: o Windows tira fotos da sua tela a cada poucos segundos para você pesquisar depois.', 'fx_svc_fabric': 'Serviço Windows AI Fabric: roda a IA do Windows no seu computador.', 'fx_r_avail': 'Nota do Windows: o Copilot está disponível para você?', 'fx_r_reason': 'Nota do Windows: por que o Copilot está desligado', 'fx_r_turnoff_me': 'Política para a sua conta: desligar o Copilot no Windows (a barra lateral antiga; o app Copilot novo a ignora)', 'fx_r_turnoff_all': 'Política para todas as contas: desligar o Copilot no Windows (a barra lateral antiga; o app Copilot novo a ignora)', 'fx_r_button': 'Botão do Copilot na barra de tarefas', 'fx_r_recall_snap': 'Política: o Recall salva fotos da sua tela', 'fx_r_recall_allow': 'Política: o Recall pode ser ligado', 'fx_r_clicktodo': 'Política: Click to Do (ações de IA sobre o que está na tela)', 'fx_r_edge_side': 'Política do Edge: a barra lateral com o botão do Copilot', 'fx_r_edge_page': 'Política do Edge: o Copilot pode ler a página em que você está', 'fx_r_edge_icon': 'Política do Edge: o ícone de chat do Microsoft 365 Copilot', 'fx_l_run': 'Inicia com o Windows', 'fx_l_task': 'Tarefa agendada', 'fx_l_github': 'Atalho para o GitHub Copilot: o assistente de programação do GitHub, um produto diferente do Microsoft Copilot.', 'fx_l_ms': 'Atalho para o Microsoft Copilot', 'fx_l_alias': 'Nome de comando que abre o app Copilot', 'fx_b_nano': 'Gemini Nano no {b_}: o modelo de IA generativa do Google (escreve e resume texto). O navegador o baixa sozinho.', 'fx_b_phi': 'Phi no {b_}: o modelo de IA generativa da Microsoft (escreve e resume texto). O navegador o baixa sozinho.', 'fx_b_store': '{b_}: pequenos modelos de previsão (ordenar páginas, avisos de golpe, sugestões em formulários). Não é um chat de IA.', 'fx_b_suggest': '{b_}: modelo da barra de endereços que adivinha o que você digita.', 'fx_b_lang': '{b_}: detector de idioma que diz em que idioma está uma página, para tradução.', 'fx_b_translate': '{b_}: tradução que roda no seu computador.', 'fx_b_speech': '{b_}: reconhecimento de voz (legendas ao vivo, ditado).', 'fx_b_screenai': '{b_}: IA de tela que lê o texto de imagens e PDFs.', 'fx_b_manifest': '{b_}: a lista dos modelos que baixou.', 'fx_b_autofill': '{b_}: modelo de IA de preenchimento que adivinha o que escrever em formulários.', 'fx_b_unknown': '{b_}: uma pasta cujo nome diz model; não está na lista de nomes conhecidos.', 'fx_f_pref': 'Configuração de IA do Firefox', 'fx_f_models': 'Arquivos dos modelos de IA do Firefox (banco de dados {db})', 'fx_s_you': 'instalado para a sua conta ({n}, versão {v})', 'fx_s_system': 'parte do Windows ({n}, versão {v}); não pode ser desinstalado', 'fx_s_staged': 'conta {u}: baixado e esperando; o Windows o instala no próximo login dessa conta ({n} {v})', 'fx_s_other_acc': 'conta {u}: {st} ({n} {v})', 'fx_s_prov': 'provisionado: o Windows o instala em cada conta nova ({n} {v})', 'fx_s_folder': 'seus arquivos estão na pasta WindowsApps ({n})', 'fx_s_orphan': 'deixado para trás: o app saiu da sua conta, os dados ficaram ({n})', 'fx_s_appdata': 'os dados do app; o app está instalado ({n})', 'fx_s_noadmin': 'não verificado: só um administrador pode olhar', 'fx_s_autostart': 'inicia a cada login', 'fx_s_shortcut': 'um atalho no menu Iniciar', 'fx_s_alias': 'um nome de comando na sua conta', 'fx_s_gen': 'um modelo de IA generativa no seu disco', 'fx_s_small': 'no seu disco', 'fx_v_no': 'não', 'fx_v_yes': 'sim', 'fx_v_off': 'desligado', 'fx_v_on': 'ligado', 'fx_v_hidden': 'oculto', 'fx_v_shown': 'visível', 'fx_v_unset': 'não definido: vale o padrão do programa', 'fx_v_raw': '= {v}', 'fx_v_auto': 'inicia sozinho (agora: {run})', 'fx_v_manual': 'inicia quando algo pede (agora: {run})', 'fx_v_disabled': 'desativado (agora: {run})', 'fx_v_boot': 'inicia com o Windows (agora: {run})', 'fx_h_info': 'só informativo', 'fx_h_choice4': 'a escolha 4 o remove (como administrador: para todas as contas e para as novas)', 'fx_h_windows': 'parte do Windows: fica; uma política o desliga', 'fx_h_left': 'o app saiu e esta pasta só guarda o que ele salvou; a verificação não move nada', 'fx_h_feature': "muda-se em 'Ativar ou desativar recursos do Windows' (Recall), como administrador", 'fx_h_admin': 'abra o limpador como administrador e escolha 8 de novo para vê-los', 'fx_h_startup': 'Gerenciador de Tarefas > Aplicativos de inicialização, ou o Agendador de Tarefas, o desliga', 'fx_h_browser': 'não mova com o navegador aberto; o navegador o baixa de novo se os recursos de IA não estiverem desligados nas configurações'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'fx_a_models': 'AI model files found by their file type, anywhere in the program folders', 'fx_m_found': '{app}: {k} AI model files', 'fx_s_kinds': 'kinds: {kinds}', 'fx_h_model': 'find out first which program keeps them; that program may need them to work. This check moves nothing.', 'fx_e_gguf': 'language model (GGUF, for llama.cpp, Ollama, LM Studio)', 'fx_e_weights': 'model weights (safetensors)', 'fx_e_onnx': 'ONNX model', 'fx_e_tflite': 'TensorFlow Lite model', 'fx_e_torch': 'PyTorch model', 'fx_e_coreml': 'Apple Core ML model'}, 'ro': {'fx_a_models': 'Fișiere de modele AI găsite după tipul fișierului, oriunde în folderele programelor', 'fx_m_found': '{app}: {k} fișiere de modele AI', 'fx_s_kinds': 'tipuri: {kinds}', 'fx_h_model': 'află întâi ce program le ține; programul poate avea nevoie de ele ca să meargă. Verificarea nu mută nimic.', 'fx_e_gguf': 'model de limbaj (GGUF, pentru llama.cpp, Ollama, LM Studio)', 'fx_e_weights': 'greutăți de model (safetensors)', 'fx_e_onnx': 'model ONNX', 'fx_e_tflite': 'model TensorFlow Lite', 'fx_e_torch': 'model PyTorch', 'fx_e_coreml': 'model Apple Core ML'}, 'es': {'fx_a_models': 'Archivos de modelos de IA encontrados por su tipo, en cualquier carpeta de programas', 'fx_m_found': '{app}: {k} archivos de modelos de IA', 'fx_s_kinds': 'tipos: {kinds}', 'fx_h_model': 'averigua primero qué programa los guarda; puede necesitarlos para funcionar. La revisión no mueve nada.', 'fx_e_gguf': 'modelo de lenguaje (GGUF, para llama.cpp, Ollama, LM Studio)', 'fx_e_weights': 'pesos de modelo (safetensors)', 'fx_e_onnx': 'modelo ONNX', 'fx_e_tflite': 'modelo TensorFlow Lite', 'fx_e_torch': 'modelo PyTorch', 'fx_e_coreml': 'modelo Apple Core ML'}, 'it': {'fx_a_models': 'File di modelli IA trovati dal tipo di file, ovunque nelle cartelle dei programmi', 'fx_m_found': '{app}: {k} file di modelli IA', 'fx_s_kinds': 'tipi: {kinds}', 'fx_h_model': 'scopri prima quale programma li tiene; potrebbe servirgli per funzionare. Il controllo non sposta niente.', 'fx_e_gguf': 'modello linguistico (GGUF, per llama.cpp, Ollama, LM Studio)', 'fx_e_weights': 'pesi del modello (safetensors)', 'fx_e_onnx': 'modello ONNX', 'fx_e_tflite': 'modello TensorFlow Lite', 'fx_e_torch': 'modello PyTorch', 'fx_e_coreml': 'modello Apple Core ML'}, 'fr': {'fx_a_models': 'Fichiers de modèles IA trouvés par leur type, partout dans les dossiers des programmes', 'fx_m_found': '{app} : {k} fichiers de modèles IA', 'fx_s_kinds': 'types : {kinds}', 'fx_h_model': "trouvez d'abord quel programme les garde ; il peut en avoir besoin pour marcher. Le contrôle ne déplace rien.", 'fx_e_gguf': 'modèle de langage (GGUF, pour llama.cpp, Ollama, LM Studio)', 'fx_e_weights': 'poids de modèle (safetensors)', 'fx_e_onnx': 'modèle ONNX', 'fx_e_tflite': 'modèle TensorFlow Lite', 'fx_e_torch': 'modèle PyTorch', 'fx_e_coreml': 'modèle Apple Core ML'}, 'de': {'fx_a_models': 'KI-Modelldateien, an ihrem Dateityp erkannt, überall in den Programmordnern', 'fx_m_found': '{app}: {k} KI-Modelldateien', 'fx_s_kinds': 'Arten: {kinds}', 'fx_h_model': 'finde zuerst heraus, welches Programm sie behält; es braucht sie vielleicht. Die Prüfung verschiebt nichts.', 'fx_e_gguf': 'Sprachmodell (GGUF, für llama.cpp, Ollama, LM Studio)', 'fx_e_weights': 'Modellgewichte (safetensors)', 'fx_e_onnx': 'ONNX-Modell', 'fx_e_tflite': 'TensorFlow-Lite-Modell', 'fx_e_torch': 'PyTorch-Modell', 'fx_e_coreml': 'Apple-Core-ML-Modell'}, 'pt': {'fx_a_models': 'Arquivos de modelos de IA achados pelo tipo de arquivo, em qualquer pasta de programas', 'fx_m_found': '{app}: {k} arquivos de modelos de IA', 'fx_s_kinds': 'tipos: {kinds}', 'fx_h_model': 'descubra primeiro qual programa os guarda; ele pode precisar deles para funcionar. A verificação não move nada.', 'fx_e_gguf': 'modelo de linguagem (GGUF, para llama.cpp, Ollama, LM Studio)', 'fx_e_weights': 'pesos de modelo (safetensors)', 'fx_e_onnx': 'modelo ONNX', 'fx_e_tflite': 'modelo TensorFlow Lite', 'fx_e_torch': 'modelo PyTorch', 'fx_e_coreml': 'modelo Apple Core ML'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'fx_m_found1': '{app}: 1 AI model file'}, 'ro': {'fx_m_found1': '{app}: 1 fișier de model AI'}, 'es': {'fx_m_found1': '{app}: 1 archivo de modelo de IA'}, 'it': {'fx_m_found1': '{app}: 1 file di modello IA'}, 'fr': {'fx_m_found1': '{app} : 1 fichier de modèle IA'}, 'de': {'fx_m_found1': '{app}: 1 KI-Modelldatei'}, 'pt': {'fx_m_found1': '{app}: 1 arquivo de modelo de IA'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'fx_rm_head': 'What you may send to the {bin}: {n} items. Each says what you lose.', 'fx_rm_lose': 'you lose:', 'fx_rm_ask': 'Numbers to remove (e.g. 1 3 5-7), Enter = nothing, of these {n}: ', 'fx_rm_sum': '{n} places, {b}, go to the {bin}:', 'fx_rm_open': 'browser open: close it and choose 8 again', 'fx_rm_policy': "{b_}: the browser's own rule 'do not download the AI model' is switched on, so it does not come back.", 'fx_rm_nopolicy': "{b_}: without administrator the rule 'do not download the AI model' cannot be written; the browser may download it again.", 'fx_rm_firefox': 'Firefox: its AI engine is switched off in {f}, so the models do not come back.', 'fx_lose_gen': "the browser's built-in AI writing and summarizing; nothing else changes", 'fx_lose_autofill': 'the guesses for what to type into forms; saved addresses and passwords stay', 'fx_lose_suggest': 'address-bar suggestions get a little worse until the browser downloads it again', 'fx_lose_translate': 'the offer to translate pages, until the browser downloads it again', 'fx_lose_speech': 'live captions and voice typing, until the browser downloads it again', 'fx_lose_screen': 'reading text from pictures and scanned PDFs, until the browser downloads it again', 'fx_lose_store': 'these include the scam-warning models; the browser downloads them again, until then you are less protected', 'fx_lose_unknown': 'unknown; the browser may need it and download it again', 'fx_lose_program': '{app} may stop doing what it used these files for (for example face sign-in or text predictions); find out first', 'fx_lose_profile': 'this separate browser profile and everything in it: its history, logins and settings', 'fx_lose_orphan': 'nothing: the app is gone; this is what it saved', 'fx_b_profile': 'A separate browser profile that a program or script started with its own data folder (not a browser you installed)', 'fx_s_profile': 'last used {d}; browser: {exe}', 'fx_h_profile': "if you do not know which script made it, it can go: it only holds that profile's data"}, 'ro': {'fx_rm_head': 'Ce poți trimite în {bin}: {n} lucruri. La fiecare scrie ce pierzi.', 'fx_rm_lose': 'pierzi:', 'fx_rm_ask': 'Numerele de scos (ex. 1 3 5-7), Enter = nimic, din aceste {n}: ', 'fx_rm_sum': '{n} locuri, {b}, merg în {bin}:', 'fx_rm_open': 'browserul e deschis: închide-l și alege iar 8', 'fx_rm_policy': '{b_}: regula browserului „nu descărca modelul AI” se pornește, ca să nu mai revină.', 'fx_rm_nopolicy': '{b_}: fără administrator regula „nu descărca modelul AI” nu se poate scrie; browserul îl poate descărca din nou.', 'fx_rm_firefox': 'Firefox: motorul lui AI se oprește în {f}, ca modelele să nu mai revină.', 'fx_lose_gen': 'scrisul și rezumatele cu AI din browser; nimic altceva nu se schimbă', 'fx_lose_autofill': 'ghicitul a ce scrii în formulare; adresele și parolele salvate rămân', 'fx_lose_suggest': 'sugestiile din bara de adrese devin puțin mai slabe până îl descarcă iar browserul', 'fx_lose_translate': 'oferta de a traduce pagini, până îl descarcă iar browserul', 'fx_lose_speech': 'subtitrările live și dictarea, până îl descarcă iar browserul', 'fx_lose_screen': 'citirea textului din poze și PDF-uri scanate, până îl descarcă iar browserul', 'fx_lose_store': 'printre ele sunt modelele care avertizează de înșelătorii; browserul le descarcă iar, până atunci ești mai puțin apărat', 'fx_lose_unknown': 'necunoscut; browserul poate avea nevoie de el și îl descarcă iar', 'fx_lose_program': '{app} poate să nu mai facă ce făcea cu aceste fișiere (de exemplu conectarea cu fața sau predicțiile de text); află întâi', 'fx_lose_profile': 'acest profil separat de browser și tot ce e în el: istoricul, conectările și setările lui', 'fx_lose_orphan': 'nimic: aplicația a dispărut; asta e ce a salvat ea', 'fx_b_profile': 'Un profil separat de browser, pornit de un program sau un script cu folderul lui de date (nu un browser instalat de tine)', 'fx_s_profile': 'folosit ultima dată {d}; browser: {exe}', 'fx_h_profile': 'dacă nu știi ce script l-a făcut, poate pleca: ține doar datele acelui profil'}, 'es': {'fx_rm_head': 'Lo que puedes enviar a la {bin}: {n} elementos. Cada uno dice qué pierdes.', 'fx_rm_lose': 'pierdes:', 'fx_rm_ask': 'Números a quitar (p. ej. 1 3 5-7), Enter = nada, de estos {n}: ', 'fx_rm_sum': '{n} lugares, {b}, van a la {bin}:', 'fx_rm_open': 'navegador abierto: ciérralo y elige 8 otra vez', 'fx_rm_policy': "{b_}: se enciende la regla del navegador 'no descargar el modelo de IA', para que no vuelva.", 'fx_rm_nopolicy': "{b_}: sin administrador no se puede escribir la regla 'no descargar el modelo de IA'; el navegador puede volver a descargarlo.", 'fx_rm_firefox': 'Firefox: su motor de IA se apaga en {f}, para que los modelos no vuelvan.', 'fx_lose_gen': 'la escritura y los resúmenes con IA del navegador; nada más cambia', 'fx_lose_autofill': 'las sugerencias de qué escribir en formularios; las direcciones y contraseñas guardadas se quedan', 'fx_lose_suggest': 'las sugerencias de la barra de direcciones empeoran un poco hasta que el navegador lo descargue otra vez', 'fx_lose_translate': 'la oferta de traducir páginas, hasta que el navegador lo descargue otra vez', 'fx_lose_speech': 'los subtítulos en vivo y el dictado, hasta que el navegador lo descargue otra vez', 'fx_lose_screen': 'leer texto de imágenes y PDF escaneados, hasta que el navegador lo descargue otra vez', 'fx_lose_store': 'entre ellos están los modelos de aviso de estafas; el navegador los vuelve a descargar, mientras tanto estás menos protegido', 'fx_lose_unknown': 'desconocido; el navegador puede necesitarlo y volver a descargarlo', 'fx_lose_program': '{app} puede dejar de hacer lo que hacía con estos archivos (por ejemplo inicio de sesión con la cara o predicciones de texto); averígualo antes', 'fx_lose_profile': 'este perfil de navegador aparte y todo lo que tiene: su historial, sesiones y ajustes', 'fx_lose_orphan': 'nada: la app ya no está; esto es lo que guardó', 'fx_b_profile': 'Un perfil de navegador aparte que un programa o script abrió con su propia carpeta de datos (no un navegador que instalaste)', 'fx_s_profile': 'usado por última vez {d}; navegador: {exe}', 'fx_h_profile': 'si no sabes qué script lo creó, puede irse: solo guarda los datos de ese perfil'}, 'it': {'fx_rm_head': 'Cosa puoi mandare nel {bin}: {n} elementi. Ognuno dice cosa perdi.', 'fx_rm_lose': 'perdi:', 'fx_rm_ask': 'Numeri da rimuovere (es. 1 3 5-7), Invio = niente, di questi {n}: ', 'fx_rm_sum': '{n} posti, {b}, vanno nel {bin}:', 'fx_rm_open': 'browser aperto: chiudilo e scegli di nuovo 8', 'fx_rm_policy': "{b_}: si accende la regola del browser 'non scaricare il modello IA', così non torna.", 'fx_rm_nopolicy': "{b_}: senza amministratore la regola 'non scaricare il modello IA' non si può scrivere; il browser può riscaricarlo.", 'fx_rm_firefox': 'Firefox: il suo motore IA si spegne in {f}, così i modelli non tornano.', 'fx_lose_gen': "la scrittura e i riassunti con IA del browser; nient'altro cambia", 'fx_lose_autofill': 'i suggerimenti su cosa scrivere nei moduli; indirizzi e password salvati restano', 'fx_lose_suggest': "i suggerimenti della barra degli indirizzi peggiorano un po' finché il browser non lo riscarica", 'fx_lose_translate': 'la proposta di tradurre le pagine, finché il browser non lo riscarica', 'fx_lose_speech': 'sottotitoli dal vivo e dettatura, finché il browser non lo riscarica', 'fx_lose_screen': 'leggere il testo da immagini e PDF scansionati, finché il browser non lo riscarica', 'fx_lose_store': 'tra questi ci sono i modelli che avvisano delle truffe; il browser li riscarica, nel frattempo sei meno protetto', 'fx_lose_unknown': 'sconosciuto; il browser potrebbe averne bisogno e riscaricarlo', 'fx_lose_program': '{app} potrebbe smettere di fare ciò per cui usava questi file (per esempio accesso con il volto o previsioni di testo); scoprilo prima', 'fx_lose_profile': 'questo profilo di browser separato e tutto ciò che contiene: cronologia, accessi e impostazioni', 'fx_lose_orphan': "niente: l'app non c'è più; è ciò che ha salvato", 'fx_b_profile': 'Un profilo di browser separato che un programma o uno script ha avviato con la propria cartella dati (non un browser che hai installato)', 'fx_s_profile': "usato l'ultima volta {d}; browser: {exe}", 'fx_h_profile': "se non sai quale script l'ha creato, può andare: tiene solo i dati di quel profilo"}, 'fr': {'fx_rm_head': 'Ce que vous pouvez envoyer à la {bin} : {n} éléments. Chacun dit ce que vous perdez.', 'fx_rm_lose': 'vous perdez :', 'fx_rm_ask': 'Numéros à retirer (ex. 1 3 5-7), Entrée = rien, parmi ces {n} : ', 'fx_rm_sum': '{n} emplacements, {b}, vont à la {bin} :', 'fx_rm_open': 'navigateur ouvert : fermez-le et choisissez 8 à nouveau', 'fx_rm_policy': "{b_} : la règle du navigateur « ne pas télécharger le modèle IA » est activée, pour qu'il ne revienne pas.", 'fx_rm_nopolicy': '{b_} : sans administrateur, la règle « ne pas télécharger le modèle IA » ne peut pas être écrite ; le navigateur peut le retélécharger.', 'fx_rm_firefox': 'Firefox : son moteur IA est éteint dans {f}, pour que les modèles ne reviennent pas.', 'fx_lose_gen': "l'écriture et les résumés par IA du navigateur ; rien d'autre ne change", 'fx_lose_autofill': 'les suggestions de saisie dans les formulaires ; les adresses et mots de passe enregistrés restent', 'fx_lose_suggest': "les suggestions de la barre d'adresse sont un peu moins bonnes jusqu'à ce que le navigateur le retélécharge", 'fx_lose_translate': "la proposition de traduire les pages, jusqu'à ce que le navigateur le retélécharge", 'fx_lose_speech': "les sous-titres en direct et la dictée, jusqu'à ce que le navigateur le retélécharge", 'fx_lose_screen': "la lecture du texte des images et des PDF scannés, jusqu'à ce que le navigateur le retélécharge", 'fx_lose_store': "parmi eux, les modèles d'alerte aux arnaques ; le navigateur les retélécharge, en attendant vous êtes moins protégé", 'fx_lose_unknown': 'inconnu ; le navigateur peut en avoir besoin et le retélécharger', 'fx_lose_program': "{app} peut cesser de faire ce qu'il faisait avec ces fichiers (par exemple connexion par le visage ou prédictions de texte) ; renseignez-vous d'abord", 'fx_lose_profile': "ce profil de navigateur séparé et tout ce qu'il contient : historique, connexions et réglages", 'fx_lose_orphan': "rien : l'application est partie ; c'est ce qu'elle a enregistré", 'fx_b_profile': "Un profil de navigateur séparé qu'un programme ou un script a lancé avec son propre dossier de données (pas un navigateur que vous avez installé)", 'fx_s_profile': 'utilisé pour la dernière fois {d} ; navigateur : {exe}', 'fx_h_profile': "si vous ne savez pas quel script l'a créé, il peut partir : il ne garde que les données de ce profil"}, 'de': {'fx_rm_head': 'Was du in den {bin} schicken kannst: {n} Einträge. Bei jedem steht, was du verlierst.', 'fx_rm_lose': 'du verlierst:', 'fx_rm_ask': 'Nummern zum Entfernen (z. B. 1 3 5-7), Enter = nichts, von diesen {n}: ', 'fx_rm_sum': '{n} Orte, {b}, kommen in den {bin}:', 'fx_rm_open': 'Browser offen: schließe ihn und wähle wieder 8', 'fx_rm_policy': '{b_}: die Browser-Regel „KI-Modell nicht herunterladen“ wird eingeschaltet, damit es nicht zurückkommt.', 'fx_rm_nopolicy': '{b_}: ohne Administrator kann die Regel „KI-Modell nicht herunterladen“ nicht geschrieben werden; der Browser kann es wieder herunterladen.', 'fx_rm_firefox': 'Firefox: seine KI-Engine wird in {f} ausgeschaltet, damit die Modelle nicht zurückkommen.', 'fx_lose_gen': 'das Schreiben und Zusammenfassen mit KI im Browser; sonst ändert sich nichts', 'fx_lose_autofill': 'das Erraten, was in Formulare kommt; gespeicherte Adressen und Passwörter bleiben', 'fx_lose_suggest': 'die Vorschläge der Adressleiste werden etwas schlechter, bis der Browser es wieder herunterlädt', 'fx_lose_translate': 'das Angebot, Seiten zu übersetzen, bis der Browser es wieder herunterlädt', 'fx_lose_speech': 'Live-Untertitel und Diktieren, bis der Browser es wieder herunterlädt', 'fx_lose_screen': 'Text aus Bildern und gescannten PDFs lesen, bis der Browser es wieder herunterlädt', 'fx_lose_store': 'darunter sind die Modelle für Betrugswarnungen; der Browser lädt sie wieder herunter, bis dahin bist du weniger geschützt', 'fx_lose_unknown': 'unbekannt; der Browser braucht es vielleicht und lädt es wieder herunter', 'fx_lose_program': '{app} macht vielleicht nicht mehr, wofür es diese Dateien benutzt hat (zum Beispiel Anmeldung mit dem Gesicht oder Textvorschläge); finde es zuerst heraus', 'fx_lose_profile': 'dieses getrennte Browserprofil und alles darin: Verlauf, Anmeldungen und Einstellungen', 'fx_lose_orphan': 'nichts: die App ist weg; das hat sie gespeichert', 'fx_b_profile': 'Ein getrenntes Browserprofil, das ein Programm oder Skript mit eigenem Datenordner gestartet hat (kein Browser, den du installiert hast)', 'fx_s_profile': 'zuletzt benutzt {d}; Browser: {exe}', 'fx_h_profile': 'wenn du nicht weißt, welches Skript es angelegt hat, kann es weg: es hält nur die Daten dieses Profils'}, 'pt': {'fx_rm_head': 'O que você pode mandar para a {bin}: {n} itens. Cada um diz o que você perde.', 'fx_rm_lose': 'você perde:', 'fx_rm_ask': 'Números a remover (ex. 1 3 5-7), Enter = nada, destes {n}: ', 'fx_rm_sum': '{n} lugares, {b}, vão para a {bin}:', 'fx_rm_open': 'navegador aberto: feche-o e escolha 8 de novo', 'fx_rm_policy': "{b_}: a regra do navegador 'não baixar o modelo de IA' é ligada, para ele não voltar.", 'fx_rm_nopolicy': "{b_}: sem administrador a regra 'não baixar o modelo de IA' não pode ser escrita; o navegador pode baixá-lo de novo.", 'fx_rm_firefox': 'Firefox: o motor de IA dele é desligado em {f}, para os modelos não voltarem.', 'fx_lose_gen': 'a escrita e os resumos com IA do navegador; nada mais muda', 'fx_lose_autofill': 'os palpites do que escrever em formulários; endereços e senhas salvos ficam', 'fx_lose_suggest': 'as sugestões da barra de endereços pioram um pouco até o navegador baixá-lo de novo', 'fx_lose_translate': 'a oferta de traduzir páginas, até o navegador baixá-lo de novo', 'fx_lose_speech': 'legendas ao vivo e ditado, até o navegador baixá-lo de novo', 'fx_lose_screen': 'ler texto de imagens e PDFs digitalizados, até o navegador baixá-lo de novo', 'fx_lose_store': 'entre eles estão os modelos de aviso de golpe; o navegador os baixa de novo, até lá você fica menos protegido', 'fx_lose_unknown': 'desconhecido; o navegador pode precisar dele e baixá-lo de novo', 'fx_lose_program': '{app} pode parar de fazer o que fazia com esses arquivos (por exemplo login com o rosto ou previsões de texto); descubra antes', 'fx_lose_profile': 'este perfil de navegador separado e tudo nele: histórico, logins e configurações', 'fx_lose_orphan': 'nada: o app saiu; isto é o que ele salvou', 'fx_b_profile': 'Um perfil de navegador separado que um programa ou script abriu com sua própria pasta de dados (não um navegador que você instalou)', 'fx_s_profile': 'usado pela última vez {d}; navegador: {exe}', 'fx_h_profile': 'se você não sabe qual script o criou, pode ir: só guarda os dados desse perfil'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'fx_rm_only': "only its {k} model files move; the program's folder stays (every file is listed before YES)"}, 'ro': {'fx_rm_only': 'se mută doar cele {k} fișiere de model; folderul programului rămâne (fiecare fișier e listat înainte de DA)'}, 'es': {'fx_rm_only': 'solo se mueven sus {k} archivos de modelo; la carpeta del programa se queda (cada archivo se lista antes del SÍ)'}, 'it': {'fx_rm_only': 'si spostano solo i suoi {k} file di modello; la cartella del programma resta (ogni file è elencato prima del SÌ)'}, 'fr': {'fx_rm_only': 'seuls ses {k} fichiers de modèle sont déplacés ; le dossier du programme reste (chaque fichier est listé avant le OUI)'}, 'de': {'fx_rm_only': 'nur seine {k} Modelldateien werden verschoben; der Programmordner bleibt (jede Datei steht vor dem JA in der Liste)'}, 'pt': {'fx_rm_only': 'só os seus {k} arquivos de modelo são movidos; a pasta do programa fica (cada arquivo é listado antes do SIM)'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'fx_rm_yes': 'Type YES to move exactly these to the {bin} (and write the rules above): '}, 'ro': {'fx_rm_yes': 'Scrie DA ca să mut exact acestea în {bin} (și să scriu regulile de mai sus): '}, 'es': {'fx_rm_yes': 'Escribe SÍ para mover exactamente esto a la {bin} (y escribir las reglas de arriba): '}, 'it': {'fx_rm_yes': 'Scrivi SÌ per spostare esattamente questi nel {bin} (e scrivere le regole sopra): '}, 'fr': {'fx_rm_yes': 'Tapez OUI pour déplacer exactement ceci vers la {bin} (et écrire les règles ci-dessus) : '}, 'de': {'fx_rm_yes': 'Tippe JA, um genau diese in den {bin} zu verschieben (und die Regeln oben zu schreiben): '}, 'pt': {'fx_rm_yes': 'Escreva SIM para mover exatamente isto para a {bin} (e escrever as regras acima): '}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'fx_s_profile': 'created {c}, last used {d}; browser: {exe}', 'fx_o_named': 'named in {f} (line {n}): this is what told an agent or a person to start it', 'fx_o_nobody': 'no skill, script or PowerShell history on this computer names this folder: who started it is unknown', 'fx_o_pages': 'first pages it opened: {x}', 'fx_o_ext': 'extensions in it: {x}', 'fx_o_signed': 'signed in to a Google account: whoever opens this profile is inside that account (and its email)', 'fx_o_notsigned': 'not signed in to any account'}, 'ro': {'fx_s_profile': 'creat {c}, folosit ultima dată {d}; browser: {exe}', 'fx_o_named': 'numit în {f} (rândul {n}): asta i-a spus unui agent sau unui om să-l pornească', 'fx_o_nobody': 'niciun skill, script sau istoric PowerShell de pe acest calculator nu numește folderul: nu se știe cine l-a pornit', 'fx_o_pages': 'primele pagini deschise: {x}', 'fx_o_ext': 'extensii în el: {x}', 'fx_o_signed': 'conectat la un cont Google: cine deschide profilul intră în acel cont (și în emailul lui)', 'fx_o_notsigned': 'neconectat la niciun cont'}, 'es': {'fx_s_profile': 'creado {c}, usado por última vez {d}; navegador: {exe}', 'fx_o_named': 'nombrado en {f} (línea {n}): esto le dijo a un agente o a una persona que lo abriera', 'fx_o_nobody': 'ninguna skill, script ni historial de PowerShell de este equipo nombra esta carpeta: no se sabe quién lo abrió', 'fx_o_pages': 'primeras páginas que abrió: {x}', 'fx_o_ext': 'extensiones dentro: {x}', 'fx_o_signed': 'con sesión en una cuenta de Google: quien abra este perfil entra en esa cuenta (y en su correo)', 'fx_o_notsigned': 'sin sesión en ninguna cuenta'}, 'it': {'fx_s_profile': "creato {c}, usato l'ultima volta {d}; browser: {exe}", 'fx_o_named': 'citato in {f} (riga {n}): questo ha detto a un agente o a una persona di avviarlo', 'fx_o_nobody': "nessuna skill, script o cronologia di PowerShell su questo computer cita la cartella: non si sa chi l'ha avviato", 'fx_o_pages': 'prime pagine aperte: {x}', 'fx_o_ext': 'estensioni dentro: {x}', 'fx_o_signed': "collegato a un account Google: chi apre questo profilo entra in quell'account (e nella sua email)", 'fx_o_notsigned': 'non collegato a nessun account'}, 'fr': {'fx_s_profile': 'créé {c}, utilisé pour la dernière fois {d} ; navigateur : {exe}', 'fx_o_named': "cité dans {f} (ligne {n}) : c'est ce qui a dit à un agent ou à une personne de le lancer", 'fx_o_nobody': "aucune skill, aucun script ni historique PowerShell de cet ordinateur ne cite ce dossier : on ne sait pas qui l'a lancé", 'fx_o_pages': 'premières pages ouvertes : {x}', 'fx_o_ext': 'extensions dedans : {x}', 'fx_o_signed': 'connecté à un compte Google : qui ouvre ce profil entre dans ce compte (et sa messagerie)', 'fx_o_notsigned': 'connecté à aucun compte'}, 'de': {'fx_s_profile': 'angelegt {c}, zuletzt benutzt {d}; Browser: {exe}', 'fx_o_named': 'genannt in {f} (Zeile {n}): das hat einem Agenten oder Menschen gesagt, es zu starten', 'fx_o_nobody': 'kein Skill, Skript oder PowerShell-Verlauf auf diesem Computer nennt den Ordner: wer es gestartet hat, ist unbekannt', 'fx_o_pages': 'erste geöffnete Seiten: {x}', 'fx_o_ext': 'Erweiterungen darin: {x}', 'fx_o_signed': 'bei einem Google-Konto angemeldet: wer dieses Profil öffnet, ist in diesem Konto (und seinem E-Mail)', 'fx_o_notsigned': 'bei keinem Konto angemeldet'}, 'pt': {'fx_s_profile': 'criado {c}, usado pela última vez {d}; navegador: {exe}', 'fx_o_named': 'citado em {f} (linha {n}): foi isto que disse a um agente ou a uma pessoa para abri-lo', 'fx_o_nobody': 'nenhuma skill, script ou histórico do PowerShell neste computador cita esta pasta: não se sabe quem o abriu', 'fx_o_pages': 'primeiras páginas abertas: {x}', 'fx_o_ext': 'extensões dentro: {x}', 'fx_o_signed': 'conectado a uma conta Google: quem abrir este perfil entra nessa conta (e no seu email)', 'fx_o_notsigned': 'não conectado a nenhuma conta'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'pk_keys': 'Up/Down move · PgUp/PgDn a screen · Space mark · A all/none · Right more · Enter go on · Esc back', 'pk_locked': 'cannot be chosen: {why}', 'pk_pos': 'line {k} of {n}', 'pk_marked': 'Marked: {n} of {m} that can be chosen, {b}. Nothing moves before you type YES.', 'pk_more': '(more: press Right)', 'rm_stays_one': 'stays ({why}): {p}', 'rm_gone2': 'Were on this computer, no files of theirs are left; only these traces ({n})', 'rm_tr_mui': 'Windows record that the program was run (MuiCache): {p}', 'rm_tr_compat': 'Windows record that the program was run (Compatibility Assistant): {p}', 'rm_tr_ua': 'Windows record that it was started from Start or Explorer (UserAssist): {p}', 'rm_tr_fw': 'firewall rule (shown only, the cleaner does not change it): {p}', 'rm_tr_marker': 'a small settings file in your project, it stays (it tells that AI which files to skip): {p}', 'rm_traces': '{n} traces', 'rm_lk_traces': 'only small files in your projects are left, and they stay', 'rm_models2': 'AI model files and website data ({n})', 'rm_x_models': 'Model files and website data to the {bin}: {n}, {b}', 'rm_x_records': 'Windows records to forget: {n} (each is backed up to a .reg file first)'}, 'ro': {'pk_keys': 'Sus/Jos mută · PgUp/PgDn un ecran · Spațiu bifează · A toate/niciunul · Dreapta mai mult · Enter mai departe · Esc înapoi', 'pk_locked': 'nu se poate alege: {why}', 'pk_pos': 'rândul {k} din {n}', 'pk_marked': 'Bifate: {n} din {m} care se pot alege, {b}. Nimic nu se mută până nu scrii DA.', 'pk_more': '(mai mult: apasă Dreapta)', 'rm_stays_one': 'rămâne ({why}): {p}', 'rm_gone2': 'Au fost pe calculator, nu a mai rămas niciun fișier de la ele; doar aceste urme ({n})', 'rm_tr_mui': 'însemnarea Windows că programul a fost pornit (MuiCache): {p}', 'rm_tr_compat': 'însemnarea Windows că programul a fost pornit (Compatibility Assistant): {p}', 'rm_tr_ua': 'însemnarea Windows că a fost pornit din Start sau Explorer (UserAssist): {p}', 'rm_tr_fw': 'regulă de firewall (doar arătată, cleanerul nu o schimbă): {p}', 'rm_tr_marker': 'un fișier mic de setări în proiectul tău, rămâne (îi spune acelui AI ce fișiere să sară): {p}', 'rm_traces': '{n} urme', 'rm_lk_traces': 'au rămas doar fișiere mici în proiectele tale, și ele rămân', 'rm_models2': 'Fișiere de modele AI și date de site-uri ({n})', 'rm_x_models': 'Fișiere de modele și date de site-uri la {bin}: {n}, {b}', 'rm_x_records': 'Însemnări Windows de uitat: {n} (fiecare e salvată întâi într-un fișier .reg)'}, 'es': {'pk_keys': 'Arriba/Abajo mover · RePág/AvPág una pantalla · Espacio marcar · A todo/nada · Derecha más · Enter seguir · Esc volver', 'pk_locked': 'no se puede elegir: {why}', 'pk_pos': 'línea {k} de {n}', 'pk_marked': 'Marcados: {n} de {m} que se pueden elegir, {b}. Nada se mueve antes de escribir SÍ.', 'pk_more': '(más: pulsa Derecha)', 'rm_stays_one': 'se queda ({why}): {p}', 'rm_gone2': 'Estuvieron en este equipo, no queda ningún archivo suyo; solo estos rastros ({n})', 'rm_tr_mui': 'registro de Windows de que el programa se abrió (MuiCache): {p}', 'rm_tr_compat': 'registro de Windows de que el programa se abrió (Compatibility Assistant): {p}', 'rm_tr_ua': 'registro de Windows de que se abrió desde Inicio o el Explorador (UserAssist): {p}', 'rm_tr_fw': 'regla del firewall (solo se muestra, el limpiador no la cambia): {p}', 'rm_tr_marker': 'un pequeño archivo de ajustes en tu proyecto, se queda (le dice a esa IA qué archivos saltar): {p}', 'rm_traces': '{n} rastros', 'rm_lk_traces': 'solo quedan archivos pequeños en tus proyectos, y se quedan', 'rm_models2': 'Archivos de modelos de IA y datos de sitios web ({n})', 'rm_x_models': 'Archivos de modelos y datos de sitios a la {bin}: {n}, {b}', 'rm_x_records': 'Registros de Windows que olvidar: {n} (cada uno se guarda antes en un archivo .reg)'}, 'it': {'pk_keys': 'Su/Giù muovi · PagSu/PagGiù una schermata · Spazio segna · A tutto/niente · Destra di più · Invio avanti · Esc indietro', 'pk_locked': 'non si può scegliere: {why}', 'pk_pos': 'riga {k} di {n}', 'pk_marked': 'Segnati: {n} di {m} che si possono scegliere, {b}. Niente si sposta prima che scrivi SÌ.', 'pk_more': '(di più: premi Destra)', 'rm_stays_one': 'resta ({why}): {p}', 'rm_gone2': 'Erano su questo computer, non resta nessun loro file; solo queste tracce ({n})', 'rm_tr_mui': 'nota di Windows che il programma è stato avviato (MuiCache): {p}', 'rm_tr_compat': 'nota di Windows che il programma è stato avviato (Compatibility Assistant): {p}', 'rm_tr_ua': 'nota di Windows che è stato avviato da Start o Esplora file (UserAssist): {p}', 'rm_tr_fw': 'regola del firewall (solo mostrata, il pulitore non la cambia): {p}', 'rm_tr_marker': "un piccolo file di impostazioni nel tuo progetto, resta (dice a quell'IA quali file saltare): {p}", 'rm_traces': '{n} tracce', 'rm_lk_traces': 'restano solo piccoli file nei tuoi progetti, e restano', 'rm_models2': 'File di modelli IA e dati di siti web ({n})', 'rm_x_models': 'File di modelli e dati di siti nel {bin}: {n}, {b}', 'rm_x_records': 'Note di Windows da dimenticare: {n} (ognuna salvata prima in un file .reg)'}, 'fr': {'pk_keys': 'Haut/Bas bouger · PgPréc/PgSuiv un écran · Espace cocher · A tout/rien · Droite plus · Entrée continuer · Échap retour', 'pk_locked': 'ne peut pas être choisi : {why}', 'pk_pos': 'ligne {k} sur {n}', 'pk_marked': 'Cochés : {n} sur {m} qui peuvent être choisis, {b}. Rien ne bouge avant que vous tapiez OUI.', 'pk_more': '(plus : appuyez sur Droite)', 'rm_stays_one': 'reste ({why}) : {p}', 'rm_gone2': 'Étaient sur cet ordinateur, il ne reste aucun de leurs fichiers ; seulement ces traces ({n})', 'rm_tr_mui': 'note de Windows que le programme a été lancé (MuiCache) : {p}', 'rm_tr_compat': 'note de Windows que le programme a été lancé (Compatibility Assistant) : {p}', 'rm_tr_ua': "note de Windows qu'il a été lancé depuis Démarrer ou l'Explorateur (UserAssist) : {p}", 'rm_tr_fw': 'règle du pare-feu (seulement montrée, le nettoyeur ne la change pas) : {p}', 'rm_tr_marker': 'un petit fichier de réglages dans votre projet, il reste (il dit à cette IA quels fichiers sauter) : {p}', 'rm_traces': '{n} traces', 'rm_lk_traces': 'il ne reste que de petits fichiers dans vos projets, et ils restent', 'rm_models2': "Fichiers de modèles d'IA et données de sites web ({n})", 'rm_x_models': 'Fichiers de modèles et données de sites vers la {bin} : {n}, {b}', 'rm_x_records': "Notes de Windows à oublier : {n} (chacune sauvegardée d'abord dans un fichier .reg)"}, 'de': {'pk_keys': 'Hoch/Runter bewegen · Bild hoch/runter eine Seite · Leertaste markieren · A alle/keine · Rechts mehr · Enter weiter · Esc zurück', 'pk_locked': 'kann nicht gewählt werden: {why}', 'pk_pos': 'Zeile {k} von {n}', 'pk_marked': 'Markiert: {n} von {m} wählbaren, {b}. Nichts wird verschoben, bevor du JA tippst.', 'pk_more': '(mehr: Rechts drücken)', 'rm_stays_one': 'bleibt ({why}): {p}', 'rm_gone2': 'Waren auf diesem Computer, keine ihrer Dateien ist übrig; nur diese Spuren ({n})', 'rm_tr_mui': 'Windows-Eintrag, dass das Programm gestartet wurde (MuiCache): {p}', 'rm_tr_compat': 'Windows-Eintrag, dass das Programm gestartet wurde (Compatibility Assistant): {p}', 'rm_tr_ua': 'Windows-Eintrag, dass es aus Start oder dem Explorer gestartet wurde (UserAssist): {p}', 'rm_tr_fw': 'Firewall-Regel (nur gezeigt, der Cleaner ändert sie nicht): {p}', 'rm_tr_marker': 'eine kleine Einstellungsdatei in deinem Projekt, sie bleibt (sie sagt dieser KI, welche Dateien sie auslässt): {p}', 'rm_traces': '{n} Spuren', 'rm_lk_traces': 'nur kleine Dateien in deinen Projekten sind übrig, und sie bleiben', 'rm_models2': 'KI-Modelldateien und Website-Daten ({n})', 'rm_x_models': 'Modelldateien und Website-Daten in den {bin}: {n}, {b}', 'rm_x_records': 'Windows-Einträge zum Vergessen: {n} (jeder wird zuerst in einer .reg-Datei gesichert)'}, 'pt': {'pk_keys': 'Cima/Baixo mover · PgUp/PgDn uma tela · Espaço marcar · A todos/nenhum · Direita mais · Enter seguir · Esc voltar', 'pk_locked': 'não pode ser escolhido: {why}', 'pk_pos': 'linha {k} de {n}', 'pk_marked': 'Marcados: {n} de {m} que podem ser escolhidos, {b}. Nada é movido antes de você digitar SIM.', 'pk_more': '(mais: pressione Direita)', 'rm_stays_one': 'fica ({why}): {p}', 'rm_gone2': 'Estiveram neste computador, não sobrou nenhum arquivo deles; só estes rastros ({n})', 'rm_tr_mui': 'registro do Windows de que o programa foi aberto (MuiCache): {p}', 'rm_tr_compat': 'registro do Windows de que o programa foi aberto (Compatibility Assistant): {p}', 'rm_tr_ua': 'registro do Windows de que foi aberto pelo Iniciar ou pelo Explorador (UserAssist): {p}', 'rm_tr_fw': 'regra do firewall (só mostrada, o limpador não a muda): {p}', 'rm_tr_marker': 'um pequeno arquivo de configuração no seu projeto, fica (diz a essa IA quais arquivos pular): {p}', 'rm_traces': '{n} rastros', 'rm_lk_traces': 'só restam arquivos pequenos nos seus projetos, e eles ficam', 'rm_models2': 'Arquivos de modelos de IA e dados de sites ({n})', 'rm_x_models': 'Arquivos de modelos e dados de sites para a {bin}: {n}, {b}', 'rm_x_records': 'Registros do Windows a esquecer: {n} (cada um é salvo antes num arquivo .reg)'}}.items():
    TEXT[_lang].update(_words)

for _lang, _w in {'en': '1 trace', 'ro': 'o urmă', 'es': '1 rastro', 'it': '1 traccia', 'fr': '1 trace', 'de': '1 Spur', 'pt': '1 rastro'}.items():
    TEXT[_lang]['rm_trace1'] = _w

for _lang, _words in {'en': {'fx_a_ext': 'AI extensions in the browsers', 'fx_x_ext': '{name} (extension in {b_})', 'fx_s_ext_on': 'turned on; profile {p}; version {v}', 'fx_s_ext_off': 'turned off; profile {p}; version {v}', 'fx_x_all': 'it can read and change every page you open', 'fx_x_desc': 'it says about itself: {x}', 'fx_h_ext': "remove it on the browser's own page: {u} (the browser removes it whole; sync does not bring it back)", 'fx_cmp_head': 'Since the last check ({d}): {n} new, {k} changed, {o} gone', 'fx_cmp_first': 'First AI check here: the next one will say what is new since today', 'fx_t_new': 'NEW', 'fx_t_changed': 'CHANGED', 'fx_t_gone': 'GONE', 'fx_cmp_was': 'was: {x}'}, 'ro': {'fx_a_ext': 'Extensii AI în browsere', 'fx_x_ext': '{name} (extensie în {b_})', 'fx_s_ext_on': 'pornită; profil {p}; versiunea {v}', 'fx_s_ext_off': 'oprită; profil {p}; versiunea {v}', 'fx_x_all': 'poate citi și schimba orice pagină deschizi', 'fx_x_desc': 'spune despre ea: {x}', 'fx_h_ext': 'scoate-o din pagina browserului: {u} (browserul o scoate întreagă; sincronizarea nu o aduce înapoi)', 'fx_cmp_head': 'De la verificarea trecută ({d}): {n} noi, {k} schimbate, {o} dispărute', 'fx_cmp_first': 'Prima verificare AI aici: următoarea va spune ce e nou de azi încolo', 'fx_t_new': 'NOU', 'fx_t_changed': 'SCHIMBAT', 'fx_t_gone': 'DISPĂRUT', 'fx_cmp_was': 'înainte: {x}'}, 'es': {'fx_a_ext': 'Extensiones de IA en los navegadores', 'fx_x_ext': '{name} (extensión en {b_})', 'fx_s_ext_on': 'activada; perfil {p}; versión {v}', 'fx_s_ext_off': 'desactivada; perfil {p}; versión {v}', 'fx_x_all': 'puede leer y cambiar cada página que abres', 'fx_x_desc': 'dice de sí misma: {x}', 'fx_h_ext': 'quítala en la página del navegador: {u} (el navegador la quita entera; la sincronización no la devuelve)', 'fx_cmp_head': 'Desde la última revisión ({d}): {n} nuevos, {k} cambiados, {o} desaparecidos', 'fx_cmp_first': 'Primera revisión de IA aquí: la próxima dirá qué es nuevo desde hoy', 'fx_t_new': 'NUEVO', 'fx_t_changed': 'CAMBIADO', 'fx_t_gone': 'DESAPARECIDO', 'fx_cmp_was': 'antes: {x}'}, 'it': {'fx_a_ext': 'Estensioni IA nei browser', 'fx_x_ext': '{name} (estensione in {b_})', 'fx_s_ext_on': 'attiva; profilo {p}; versione {v}', 'fx_s_ext_off': 'disattivata; profilo {p}; versione {v}', 'fx_x_all': 'può leggere e cambiare ogni pagina che apri', 'fx_x_desc': 'dice di sé: {x}', 'fx_h_ext': 'toglila dalla pagina del browser: {u} (il browser la toglie intera; la sincronizzazione non la riporta)', 'fx_cmp_head': "Dall'ultimo controllo ({d}): {n} nuovi, {k} cambiati, {o} spariti", 'fx_cmp_first': 'Primo controllo IA qui: il prossimo dirà cosa è nuovo da oggi', 'fx_t_new': 'NUOVO', 'fx_t_changed': 'CAMBIATO', 'fx_t_gone': 'SPARITO', 'fx_cmp_was': 'prima: {x}'}, 'fr': {'fx_a_ext': "Extensions d'IA dans les navigateurs", 'fx_x_ext': '{name} (extension dans {b_})', 'fx_s_ext_on': 'activée ; profil {p} ; version {v}', 'fx_s_ext_off': 'désactivée ; profil {p} ; version {v}', 'fx_x_all': 'elle peut lire et modifier chaque page que vous ouvrez', 'fx_x_desc': "elle dit d'elle-même : {x}", 'fx_h_ext': 'retirez-la sur la page du navigateur : {u} (le navigateur la retire entière ; la synchronisation ne la ramène pas)', 'fx_cmp_head': 'Depuis la dernière vérification ({d}) : {n} nouveaux, {k} changés, {o} disparus', 'fx_cmp_first': "Première vérification IA ici : la prochaine dira ce qui est nouveau depuis aujourd'hui", 'fx_t_new': 'NOUVEAU', 'fx_t_changed': 'CHANGÉ', 'fx_t_gone': 'DISPARU', 'fx_cmp_was': 'avant : {x}'}, 'de': {'fx_a_ext': 'KI-Erweiterungen in den Browsern', 'fx_x_ext': '{name} (Erweiterung in {b_})', 'fx_s_ext_on': 'eingeschaltet; Profil {p}; Version {v}', 'fx_s_ext_off': 'ausgeschaltet; Profil {p}; Version {v}', 'fx_x_all': 'sie kann jede Seite lesen und ändern, die du öffnest', 'fx_x_desc': 'sie sagt über sich: {x}', 'fx_h_ext': 'entferne sie auf der Seite des Browsers: {u} (der Browser entfernt sie ganz; die Synchronisierung bringt sie nicht zurück)', 'fx_cmp_head': 'Seit der letzten Prüfung ({d}): {n} neu, {k} geändert, {o} verschwunden', 'fx_cmp_first': 'Erste KI-Prüfung hier: die nächste sagt, was seit heute neu ist', 'fx_t_new': 'NEU', 'fx_t_changed': 'GEÄNDERT', 'fx_t_gone': 'WEG', 'fx_cmp_was': 'vorher: {x}'}, 'pt': {'fx_a_ext': 'Extensões de IA nos navegadores', 'fx_x_ext': '{name} (extensão no {b_})', 'fx_s_ext_on': 'ligada; perfil {p}; versão {v}', 'fx_s_ext_off': 'desligada; perfil {p}; versão {v}', 'fx_x_all': 'pode ler e mudar cada página que você abre', 'fx_x_desc': 'diz sobre si: {x}', 'fx_h_ext': 'remova-a na página do navegador: {u} (o navegador a remove inteira; a sincronização não a traz de volta)', 'fx_cmp_head': 'Desde a última verificação ({d}): {n} novos, {k} mudados, {o} sumidos', 'fx_cmp_first': 'Primeira verificação de IA aqui: a próxima dirá o que é novo desde hoje', 'fx_t_new': 'NOVO', 'fx_t_changed': 'MUDOU', 'fx_t_gone': 'SUMIU', 'fx_cmp_was': 'antes: {x}'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'pk_group': 'Space marks every line under this heading ({n}); press again for none', 'pk_tool': 'belongs to: {x}', 'pk_regs': 'Registry keys of uninstalled tools ({n})', 'pk_reg_note': 'saved to a .reg file first (double-click it to bring it back)', 'pk_clean': 'What should go to the bin? {n} places, {b}. Mark them one by one, by program, or all (A)'}, 'ro': {'pk_group': 'Spațiu bifează toate rândurile de sub acest titlu ({n}); încă o dată: niciunul', 'pk_tool': 'ține de: {x}', 'pk_regs': 'Chei din registru ale programelor dezinstalate ({n})', 'pk_reg_note': 'salvată întâi într-un fișier .reg (dublu-clic pe el o aduce înapoi)', 'pk_clean': 'Ce ajunge în Coș? {n} locuri, {b}. Bifează-le pe rând, pe program, sau toate (A)'}, 'es': {'pk_group': 'Espacio marca todas las líneas bajo este título ({n}); otra vez: ninguna', 'pk_tool': 'pertenece a: {x}', 'pk_regs': 'Claves del registro de herramientas desinstaladas ({n})', 'pk_reg_note': 'se guarda antes en un archivo .reg (doble clic para recuperarla)', 'pk_clean': '¿Qué va a la papelera? {n} lugares, {b}. Márcalos uno a uno, por programa o todos (A)'}, 'it': {'pk_group': 'Spazio segna tutte le righe sotto questo titolo ({n}); di nuovo: nessuna', 'pk_tool': 'appartiene a: {x}', 'pk_regs': 'Chiavi di registro dei programmi disinstallati ({n})', 'pk_reg_note': 'salvata prima in un file .reg (doppio clic per riaverla)', 'pk_clean': 'Cosa va nel cestino? {n} posti, {b}. Segnali uno per uno, per programma o tutti (A)'}, 'fr': {'pk_group': 'Espace coche toutes les lignes sous ce titre ({n}) ; encore une fois : aucune', 'pk_tool': 'appartient à : {x}', 'pk_regs': 'Clés de registre des outils désinstallés ({n})', 'pk_reg_note': "sauvegardée d'abord dans un fichier .reg (double-clic pour la remettre)", 'pk_clean': "Qu'est-ce qui va à la corbeille ? {n} emplacements, {b}. Cochez-les un par un, par programme, ou tous (A)"}, 'de': {'pk_group': 'Leertaste markiert alle Zeilen unter dieser Überschrift ({n}); nochmal: keine', 'pk_tool': 'gehört zu: {x}', 'pk_regs': 'Registry-Schlüssel deinstallierter Programme ({n})', 'pk_reg_note': 'zuerst in einer .reg-Datei gesichert (Doppelklick holt ihn zurück)', 'pk_clean': 'Was kommt in den Papierkorb? {n} Orte, {b}. Einzeln, pro Programm oder alle (A) markieren'}, 'pt': {'pk_group': 'Espaço marca todas as linhas sob este título ({n}); de novo: nenhuma', 'pk_tool': 'pertence a: {x}', 'pk_regs': 'Chaves do registro de ferramentas desinstaladas ({n})', 'pk_reg_note': 'salva antes num arquivo .reg (clique duas vezes para trazê-la de volta)', 'pk_clean': 'O que vai para a lixeira? {n} lugares, {b}. Marque um a um, por programa ou todos (A)'}}.items():
    TEXT[_lang].update(_words)

for _lang, _w in {'en': 'Back to the step-by-step list (choice 7): take the next level', 'ro': 'Înapoi la lista pas cu pas (alegerea 7): ia nivelul următor', 'es': 'Volver a la lista paso a paso (opción 7): toma el siguiente nivel', 'it': 'Torna alla lista passo per passo (scelta 7): prendi il livello successivo', 'fr': 'Retour à la liste pas à pas (choix 7) : prenez le niveau suivant', 'de': 'Zurück zur Schritt-für-Schritt-Liste (Auswahl 7): die nächste Stufe nehmen', 'pt': 'Voltar à lista passo a passo (opção 7): pegue o próximo nível'}.items():
    TEXT[_lang]['n_levels'] = _w

for _lang, _w in {'en': 'Back to choice {n} ({x}): its list again, measured again', 'ro': 'Înapoi la alegerea {n} ({x}): lista ei din nou, măsurată din nou', 'es': 'Volver a la opción {n} ({x}): su lista otra vez, medida de nuevo', 'it': 'Torna alla scelta {n} ({x}): la sua lista di nuovo, misurata di nuovo', 'fr': 'Retour au choix {n} ({x}) : sa liste à nouveau, mesurée à nouveau', 'de': 'Zurück zu Auswahl {n} ({x}): ihre Liste noch einmal, neu gemessen', 'pt': 'Voltar à opção {n} ({x}): a lista dela de novo, medida de novo'}.items():
    TEXT[_lang]['n_again'] = _w

for _lang, _words in {'en': {'zoom_hint': 'Letters too small? Press {k} (more than once) to make them bigger; {z} goes back.'}, 'ro': {'zoom_hint': 'Literele prea mici? Apasă {k} (de mai multe ori) ca să fie mai mari; {z} le aduce înapoi.'}, 'es': {'zoom_hint': '¿Letras muy pequeñas? Pulsa {k} (varias veces) para agrandarlas; {z} las devuelve.'}, 'it': {'zoom_hint': 'Lettere troppo piccole? Premi {k} (più volte) per ingrandirle; {z} le riporta indietro.'}, 'fr': {'zoom_hint': 'Lettres trop petites ? Appuyez sur {k} (plusieurs fois) pour les agrandir ; {z} revient.'}, 'de': {'zoom_hint': 'Schrift zu klein? Drücke {k} (mehrmals), um sie zu vergrößern; {z} setzt sie zurück.'}, 'pt': {'zoom_hint': 'Letras pequenas demais? Pressione {k} (várias vezes) para aumentar; {z} volta ao normal.'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'zoom_hint': 'Letters too small? Hold {k} and press the + key (the one with =, no Shift), or {k} and the mouse wheel up; {z} goes back.'}, 'ro': {'zoom_hint': 'Literele prea mici? Ține {k} și apasă tasta + (cea cu =, fără Shift), sau {k} și rotița mouse-ului în sus; {z} le aduce înapoi.'}, 'es': {'zoom_hint': '¿Letras muy pequeñas? Mantén {k} y pulsa la tecla + (la del =, sin Mayús), o {k} y la rueda del ratón hacia arriba; {z} las devuelve.'}, 'it': {'zoom_hint': 'Lettere troppo piccole? Tieni {k} e premi il tasto + (quello con =, senza Maiusc), o {k} e la rotella del mouse in su; {z} le riporta indietro.'}, 'fr': {'zoom_hint': 'Lettres trop petites ? Maintenez {k} et appuyez sur la touche + (celle avec =, sans Maj), ou {k} et la molette de la souris vers le haut ; {z} revient.'}, 'de': {'zoom_hint': 'Schrift zu klein? Halte {k} und drücke die Taste + (die mit =, ohne Umschalt), oder {k} und das Mausrad nach oben; {z} setzt sie zurück.'}, 'pt': {'zoom_hint': 'Letras pequenas demais? Segure {k} e pressione a tecla + (a do =, sem Shift), ou {k} e a roda do mouse para cima; {z} volta ao normal.'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'zoom_type': 'Letters too small? Type + and press Enter, at any question (as often as you like); - makes them smaller.'}, 'ro': {'zoom_type': 'Literele prea mici? Scrie + și apasă Enter, la orice întrebare (de câte ori vrei); - le face mai mici.'}, 'es': {'zoom_type': '¿Letras muy pequeñas? Escribe + y pulsa Enter, en cualquier pregunta (las veces que quieras); - las achica.'}, 'it': {'zoom_type': 'Lettere troppo piccole? Scrivi + e premi Invio, a qualsiasi domanda (quante volte vuoi); - le rimpicciolisce.'}, 'fr': {'zoom_type': "Lettres trop petites ? Tapez + puis Entrée, à n'importe quelle question (autant de fois que vous voulez) ; - les réduit."}, 'de': {'zoom_type': 'Schrift zu klein? Tippe + und drücke Enter, bei jeder Frage (so oft du willst); - macht sie kleiner.'}, 'pt': {'zoom_type': 'Letras pequenas demais? Digite + e pressione Enter, em qualquer pergunta (quantas vezes quiser); - diminui.'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'pk_keys': 'Up/Down move · PgUp/PgDn a screen · Space mark · A all/none · C copy path · O open folder · Right more · Enter go on · Esc back', 'pk_copied': 'Copied: {p}  (paste it anywhere with Ctrl V)', 'pk_nocopy': 'Could not copy here: press O to open the folder, or use the full list file', 'pk_opened': 'Shown in the file manager: {p}', 'pk_noopen': 'Could not open the file manager here', 'pk_nopath': 'This is a heading: move to a line to copy or open its path', 'list_hint': 'Every path, in full, to copy: type L and press Enter (opens {f})', 'list_opened': 'Opened in the text editor: {f}', 'list_noopen': 'Could not open it; it is here: {f}', 'paths_hint': 'Every path can be copied: in a list press C (copy) or O (open the folder); at a question type L and Enter for the full list.', 'paths_hint_links': 'Every path can be copied and opened: Ctrl + click a path opens it; in a list press C (copy) or O (open the folder); at a question type L and Enter for the full list.'}, 'ro': {'pk_keys': 'Sus/Jos mută · PgUp/PgDn un ecran · Spațiu bifează · A toate/niciunul · C copiază calea · O deschide folderul · Dreapta mai mult · Enter mai departe · Esc înapoi', 'pk_copied': 'Copiat: {p}  (îl lipești oriunde cu Ctrl V)', 'pk_nocopy': 'Nu am putut copia aici: apasă O ca să deschizi folderul, sau folosește fișierul cu lista întreagă', 'pk_opened': 'Arătat în managerul de fișiere: {p}', 'pk_noopen': 'Nu am putut deschide managerul de fișiere aici', 'pk_nopath': 'Acesta e un titlu: mergi pe un rând ca să-i copiezi sau deschizi calea', 'list_hint': 'Toate căile, întregi, de copiat: scrie L și apasă Enter (deschide {f})', 'list_opened': 'Deschis în editorul de text: {f}', 'list_noopen': 'Nu l-am putut deschide; e aici: {f}', 'paths_hint': 'Orice cale se poate copia: într-o listă apasă C (copiază) sau O (deschide folderul); la o întrebare scrie L și Enter pentru lista întreagă.', 'paths_hint_links': 'Orice cale se poate copia și deschide: Ctrl + clic pe o cale o deschide; într-o listă apasă C (copiază) sau O (deschide folderul); la o întrebare scrie L și Enter pentru lista întreagă.'}, 'es': {'pk_keys': 'Arriba/Abajo mover · RePág/AvPág una pantalla · Espacio marcar · A todo/nada · C copiar ruta · O abrir carpeta · Derecha más · Enter seguir · Esc volver', 'pk_copied': 'Copiado: {p}  (pégalo donde quieras con Ctrl V)', 'pk_nocopy': 'No se pudo copiar aquí: pulsa O para abrir la carpeta, o usa el archivo con la lista completa', 'pk_opened': 'Mostrado en el explorador de archivos: {p}', 'pk_noopen': 'No se pudo abrir el explorador de archivos aquí', 'pk_nopath': 'Esto es un título: ve a una línea para copiar o abrir su ruta', 'list_hint': 'Todas las rutas, completas, para copiar: escribe L y pulsa Enter (abre {f})', 'list_opened': 'Abierto en el editor de texto: {f}', 'list_noopen': 'No se pudo abrir; está aquí: {f}', 'paths_hint': 'Cualquier ruta se puede copiar: en una lista pulsa C (copiar) u O (abrir la carpeta); en una pregunta escribe L y Enter para la lista completa.', 'paths_hint_links': 'Cualquier ruta se puede copiar y abrir: Ctrl + clic en una ruta la abre; en una lista pulsa C (copiar) u O (abrir la carpeta); en una pregunta escribe L y Enter para la lista completa.'}, 'it': {'pk_keys': 'Su/Giù muovi · PagSu/PagGiù una schermata · Spazio segna · A tutto/niente · C copia percorso · O apri cartella · Destra di più · Invio avanti · Esc indietro', 'pk_copied': 'Copiato: {p}  (incollalo dove vuoi con Ctrl V)', 'pk_nocopy': 'Impossibile copiare qui: premi O per aprire la cartella, o usa il file con la lista completa', 'pk_opened': 'Mostrato in Esplora file: {p}', 'pk_noopen': 'Impossibile aprire Esplora file qui', 'pk_nopath': 'Questo è un titolo: vai su una riga per copiare o aprire il suo percorso', 'list_hint': 'Tutti i percorsi, interi, da copiare: scrivi L e premi Invio (apre {f})', 'list_opened': "Aperto nell'editor di testo: {f}", 'list_noopen': 'Impossibile aprirlo; è qui: {f}', 'paths_hint': 'Ogni percorso si può copiare: in una lista premi C (copia) o O (apri la cartella); a una domanda scrivi L e Invio per la lista completa.', 'paths_hint_links': 'Ogni percorso si può copiare e aprire: Ctrl + clic su un percorso lo apre; in una lista premi C (copia) o O (apri la cartella); a una domanda scrivi L e Invio per la lista completa.'}, 'fr': {'pk_keys': 'Haut/Bas bouger · PgPréc/PgSuiv un écran · Espace cocher · A tout/rien · C copier le chemin · O ouvrir le dossier · Droite plus · Entrée continuer · Échap retour', 'pk_copied': 'Copié : {p}  (collez-le où vous voulez avec Ctrl V)', 'pk_nocopy': 'Impossible de copier ici : appuyez sur O pour ouvrir le dossier, ou utilisez le fichier avec la liste complète', 'pk_opened': "Montré dans l'explorateur de fichiers : {p}", 'pk_noopen': "Impossible d'ouvrir l'explorateur de fichiers ici", 'pk_nopath': 'Ceci est un titre : allez sur une ligne pour copier ou ouvrir son chemin', 'list_hint': 'Tous les chemins, en entier, à copier : tapez L puis Entrée (ouvre {f})', 'list_opened': "Ouvert dans l'éditeur de texte : {f}", 'list_noopen': "Impossible de l'ouvrir ; il est ici : {f}", 'paths_hint': 'Chaque chemin peut être copié : dans une liste appuyez sur C (copier) ou O (ouvrir le dossier) ; à une question tapez L puis Entrée pour la liste complète.', 'paths_hint_links': "Chaque chemin peut être copié et ouvert : Ctrl + clic sur un chemin l'ouvre ; dans une liste appuyez sur C (copier) ou O (ouvrir le dossier) ; à une question tapez L puis Entrée pour la liste complète."}, 'de': {'pk_keys': 'Hoch/Runter bewegen · Bild hoch/runter eine Seite · Leertaste markieren · A alle/keine · C Pfad kopieren · O Ordner öffnen · Rechts mehr · Enter weiter · Esc zurück', 'pk_copied': 'Kopiert: {p}  (mit Strg V überall einfügen)', 'pk_nocopy': 'Kopieren geht hier nicht: drücke O, um den Ordner zu öffnen, oder nimm die Datei mit der ganzen Liste', 'pk_opened': 'Im Datei-Explorer gezeigt: {p}', 'pk_noopen': 'Der Datei-Explorer ließ sich hier nicht öffnen', 'pk_nopath': 'Das ist eine Überschrift: geh auf eine Zeile, um ihren Pfad zu kopieren oder zu öffnen', 'list_hint': 'Alle Pfade, vollständig, zum Kopieren: tippe L und drücke Enter (öffnet {f})', 'list_opened': 'Im Texteditor geöffnet: {f}', 'list_noopen': 'Ließ sich nicht öffnen; sie liegt hier: {f}', 'paths_hint': 'Jeder Pfad lässt sich kopieren: in einer Liste C (kopieren) oder O (Ordner öffnen) drücken; bei einer Frage L und Enter für die ganze Liste.', 'paths_hint_links': 'Jeder Pfad lässt sich kopieren und öffnen: Strg + Klick auf einen Pfad öffnet ihn; in einer Liste C (kopieren) oder O (Ordner öffnen) drücken; bei einer Frage L und Enter für die ganze Liste.'}, 'pt': {'pk_keys': 'Cima/Baixo mover · PgUp/PgDn uma tela · Espaço marcar · A todos/nenhum · C copiar caminho · O abrir pasta · Direita mais · Enter seguir · Esc voltar', 'pk_copied': 'Copiado: {p}  (cole onde quiser com Ctrl V)', 'pk_nocopy': 'Não foi possível copiar aqui: pressione O para abrir a pasta, ou use o arquivo com a lista completa', 'pk_opened': 'Mostrado no gerenciador de arquivos: {p}', 'pk_noopen': 'Não foi possível abrir o gerenciador de arquivos aqui', 'pk_nopath': 'Isto é um título: vá para uma linha para copiar ou abrir o caminho dela', 'list_hint': 'Todos os caminhos, completos, para copiar: digite L e pressione Enter (abre {f})', 'list_opened': 'Aberto no editor de texto: {f}', 'list_noopen': 'Não foi possível abrir; está aqui: {f}', 'paths_hint': 'Qualquer caminho pode ser copiado: numa lista pressione C (copiar) ou O (abrir a pasta); numa pergunta digite L e Enter para a lista completa.', 'paths_hint_links': 'Qualquer caminho pode ser copiado e aberto: Ctrl + clique num caminho o abre; numa lista pressione C (copiar) ou O (abrir a pasta); numa pergunta digite L e Enter para a lista completa.'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'k_tag_x': 'CACHE', 'k_tag_l': 'LOGS', 'k_tag_p': 'TEMP WORK', 'k_tag_m': 'MODEL', 'k_tag_w': 'SITE DATA', 'k_tag_s': 'HISTORY', 'k_tag_d': 'DATABASE', 'k_tag_c': 'SETTINGS', 'k_tag_e': 'ADD-ON', 'k_tag_b': 'PROGRAM', 'k_tag_o': 'UNKNOWN', 'k_tag_r': 'REGISTRY', 'k_lose_x': 'nothing you need: the program rebuilds it by itself (it may start a little slower once)', 'k_lose_l': 'nothing you need: notes of what the program did, kept for fixing problems', 'k_lose_p': "the AI's temporary work files from past sessions; close the AI first, an open session may still use its own", 'k_lose_m': 'the model file: the AI downloads it again when you use it (often several GB)', 'k_lose_w': "what a website's AI saved in your browser: the site may ask you to sign in or download again", 'k_lose_s': 'YOUR CONVERSATIONS: past chats and sessions can no longer be opened or continued in the app', 'k_lose_d': "the program's own database (history and settings inside it): the app starts like new", 'k_lose_c': 'YOUR SETTINGS: the app forgets how you set it up (rules, servers, preferences)', 'k_lose_e': 'add-ons you installed: install them again if you want them back', 'k_lose_b': 'program files: the program may stop working until you install it again', 'k_lose_o': 'not known what this is: open it (O) and look before you choose it', 'lose_you': 'You lose: {l}', 'lose_head': 'What you chose, by kind, and what you lose:', 'lose_warn': '{n} of them ({b}) are YOURS: conversations, settings or data. Type YES only if you are sure.', 'lose_back': 'Everything goes to the {bin}: until you empty it, you can put any of it back.', 'pk_a_safe': 'A marked only what comes back by itself or is temporary. HISTORY, SETTINGS and the like: Space on their heading, on purpose.'}, 'ro': {'k_tag_x': 'CACHE', 'k_tag_l': 'JURNALE', 'k_tag_p': 'LUCRU TEMP', 'k_tag_m': 'MODEL', 'k_tag_w': 'DATE SITE', 'k_tag_s': 'ISTORIC', 'k_tag_d': 'BAZĂ DATE', 'k_tag_c': 'SETĂRI', 'k_tag_e': 'EXTENSIE', 'k_tag_b': 'PROGRAM', 'k_tag_o': 'NECUNOSCUT', 'k_tag_r': 'REGISTRU', 'k_lose_x': 'nimic de care ai nevoie: programul îl reface singur (poate porni puțin mai încet o dată)', 'k_lose_l': 'nimic de care ai nevoie: notițe despre ce a făcut programul, păstrate pentru depanare', 'k_lose_p': 'fișierele de lucru temporare ale AI-ului din sesiuni trecute; închide întâi AI-ul, o sesiune deschisă le poate folosi încă', 'k_lose_m': 'fișierul modelului: AI-ul îl descarcă din nou când îl folosești (adesea câțiva GB)', 'k_lose_w': 'ce a salvat AI-ul unui site în browser: site-ul îți poate cere să te conectezi sau să descarci din nou', 'k_lose_s': 'CONVERSAȚIILE TALE: discuțiile și sesiunile trecute nu mai pot fi deschise sau continuate în aplicație', 'k_lose_d': 'baza de date a programului (istoric și setări în ea): aplicația pornește ca nouă', 'k_lose_c': 'SETĂRILE TALE: aplicația uită cum ai configurat-o (reguli, servere, preferințe)', 'k_lose_e': 'extensii instalate de tine: le instalezi din nou dacă le vrei înapoi', 'k_lose_b': 'fișierele programului: programul poate să nu mai meargă până îl instalezi din nou', 'k_lose_o': 'nu se știe ce e: deschide-l (O) și uită-te înainte să-l alegi', 'lose_you': 'Pierzi: {l}', 'lose_head': 'Ce ai ales, pe feluri, și ce pierzi:', 'lose_warn': '{n} dintre ele ({b}) sunt ALE TALE: conversații, setări sau date. Scrie DA doar dacă ești sigur.', 'lose_back': 'Totul ajunge în {bin}: până îl golești, poți pune orice înapoi.', 'pk_a_safe': 'A a bifat doar ce se reface singur sau e temporar. ISTORIC, SETĂRI și altele: Spațiu pe titlul lor, cu bună știință.'}, 'es': {'k_tag_x': 'CACHÉ', 'k_tag_l': 'REGISTROS', 'k_tag_p': 'TEMPORAL', 'k_tag_m': 'MODELO', 'k_tag_w': 'DATOS WEB', 'k_tag_s': 'HISTORIAL', 'k_tag_d': 'BASE DATOS', 'k_tag_c': 'AJUSTES', 'k_tag_e': 'EXTENSIÓN', 'k_tag_b': 'PROGRAMA', 'k_tag_o': 'DESCONOC.', 'k_tag_r': 'REGISTRO', 'k_lose_x': 'nada que necesites: el programa lo rehace solo (puede tardar un poco más una vez)', 'k_lose_l': 'nada que necesites: notas de lo que hizo el programa, para arreglar problemas', 'k_lose_p': 'archivos de trabajo temporales de la IA de sesiones pasadas; cierra antes la IA, una sesión abierta aún puede usarlos', 'k_lose_m': 'el archivo del modelo: la IA lo descarga de nuevo cuando lo uses (a menudo varios GB)', 'k_lose_w': 'lo que la IA de un sitio guardó en tu navegador: el sitio puede pedirte entrar o descargar de nuevo', 'k_lose_s': 'TUS CONVERSACIONES: los chats y sesiones pasados ya no se pueden abrir ni continuar en la aplicación', 'k_lose_d': 'la base de datos del programa (historial y ajustes dentro): la aplicación empieza como nueva', 'k_lose_c': 'TUS AJUSTES: la aplicación olvida cómo la configuraste (reglas, servidores, preferencias)', 'k_lose_e': 'complementos que instalaste: vuelve a instalarlos si los quieres', 'k_lose_b': 'archivos del programa: puede dejar de funcionar hasta que lo instales de nuevo', 'k_lose_o': 'no se sabe qué es: ábrelo (O) y míralo antes de elegirlo', 'lose_you': 'Pierdes: {l}', 'lose_head': 'Lo que elegiste, por tipo, y lo que pierdes:', 'lose_warn': '{n} de ellos ({b}) son TUYOS: conversaciones, ajustes o datos. Escribe SÍ solo si estás seguro.', 'lose_back': 'Todo va a la {bin}: hasta que la vacíes, puedes devolver cualquier cosa.', 'pk_a_safe': 'A marcó solo lo que se rehace solo o es temporal. HISTORIAL, AJUSTES y demás: Espacio en su título, a propósito.'}, 'it': {'k_tag_x': 'CACHE', 'k_tag_l': 'LOG', 'k_tag_p': 'TEMPORANEI', 'k_tag_m': 'MODELLO', 'k_tag_w': 'DATI SITO', 'k_tag_s': 'CRONOLOGIA', 'k_tag_d': 'DATABASE', 'k_tag_c': 'IMPOSTAZ.', 'k_tag_e': 'ESTENSIONE', 'k_tag_b': 'PROGRAMMA', 'k_tag_o': 'IGNOTO', 'k_tag_r': 'REGISTRO', 'k_lose_x': "niente che ti serva: il programma lo ricrea da solo (può partire un po' più lento una volta)", 'k_lose_l': 'niente che ti serva: note di ciò che ha fatto il programma, per risolvere problemi', 'k_lose_p': "file di lavoro temporanei dell'IA da sessioni passate; chiudi prima l'IA, una sessione aperta può usarli ancora", 'k_lose_m': "il file del modello: l'IA lo scarica di nuovo quando lo usi (spesso diversi GB)", 'k_lose_w': "ciò che l'IA di un sito ha salvato nel browser: il sito può chiederti di accedere o scaricare di nuovo", 'k_lose_s': "LE TUE CONVERSAZIONI: chat e sessioni passate non si possono più aprire né continuare nell'app", 'k_lose_d': "il database del programma (cronologia e impostazioni dentro): l'app riparte come nuova", 'k_lose_c': "LE TUE IMPOSTAZIONI: l'app dimentica come l'hai configurata (regole, server, preferenze)", 'k_lose_e': 'componenti che hai installato: reinstallali se li vuoi', 'k_lose_b': 'file del programma: può smettere di funzionare finché non lo reinstalli', 'k_lose_o': "non si sa cos'è: aprilo (O) e guarda prima di sceglierlo", 'lose_you': 'Perdi: {l}', 'lose_head': 'Cosa hai scelto, per tipo, e cosa perdi:', 'lose_warn': '{n} di questi ({b}) sono TUOI: conversazioni, impostazioni o dati. Scrivi SÌ solo se sei sicuro.', 'lose_back': 'Tutto va nel {bin}: finché non lo svuoti, puoi rimettere a posto qualsiasi cosa.', 'pk_a_safe': 'A ha segnato solo ciò che si ricrea da solo o è temporaneo. CRONOLOGIA, IMPOSTAZIONI e simili: Spazio sul loro titolo, apposta.'}, 'fr': {'k_tag_x': 'CACHE', 'k_tag_l': 'JOURNAUX', 'k_tag_p': 'TEMPORAIRE', 'k_tag_m': 'MODÈLE', 'k_tag_w': 'DONN. SITE', 'k_tag_s': 'HISTORIQUE', 'k_tag_d': 'BASE DONN.', 'k_tag_c': 'RÉGLAGES', 'k_tag_e': 'EXTENSION', 'k_tag_b': 'PROGRAMME', 'k_tag_o': 'INCONNU', 'k_tag_r': 'REGISTRE', 'k_lose_x': 'rien dont vous avez besoin : le programme le refait tout seul (il peut démarrer un peu plus lentement une fois)', 'k_lose_l': "rien dont vous avez besoin : des notes sur ce qu'a fait le programme, pour régler des problèmes", 'k_lose_p': "fichiers de travail temporaires de l'IA des sessions passées ; fermez d'abord l'IA, une session ouverte peut encore s'en servir", 'k_lose_m': "le fichier du modèle : l'IA le télécharge à nouveau quand vous l'utilisez (souvent plusieurs Go)", 'k_lose_w': "ce que l'IA d'un site a enregistré dans votre navigateur : le site peut vous demander de vous reconnecter ou de retélécharger", 'k_lose_s': "VOS CONVERSATIONS : les discussions et sessions passées ne peuvent plus être ouvertes ni reprises dans l'application", 'k_lose_d': "la base de données du programme (historique et réglages dedans) : l'application repart à neuf", 'k_lose_c': "VOS RÉGLAGES : l'application oublie comment vous l'avez configurée (règles, serveurs, préférences)", 'k_lose_e': 'modules que vous avez installés : réinstallez-les si vous les voulez', 'k_lose_b': "fichiers du programme : il peut cesser de fonctionner jusqu'à ce que vous le réinstalliez", 'k_lose_o': "on ne sait pas ce que c'est : ouvrez-le (O) et regardez avant de le choisir", 'lose_you': 'Vous perdez : {l}', 'lose_head': 'Ce que vous avez choisi, par type, et ce que vous perdez :', 'lose_warn': "{n} d'entre eux ({b}) sont À VOUS : conversations, réglages ou données. Tapez OUI seulement si vous êtes sûr.", 'lose_back': 'Tout va dans la {bin} : tant que vous ne la videz pas, vous pouvez tout remettre.', 'pk_a_safe': 'A a coché seulement ce qui se refait tout seul ou est temporaire. HISTORIQUE, RÉGLAGES etc. : Espace sur leur titre, exprès.'}, 'de': {'k_tag_x': 'CACHE', 'k_tag_l': 'PROTOKOLLE', 'k_tag_p': 'TEMP-ARBEIT', 'k_tag_m': 'MODELL', 'k_tag_w': 'WEBDATEN', 'k_tag_s': 'VERLAUF', 'k_tag_d': 'DATENBANK', 'k_tag_c': 'EINSTELL.', 'k_tag_e': 'ERWEITER.', 'k_tag_b': 'PROGRAMM', 'k_tag_o': 'UNBEKANNT', 'k_tag_r': 'REGISTRY', 'k_lose_x': 'nichts, was du brauchst: das Programm baut es selbst neu auf (startet einmal etwas langsamer)', 'k_lose_l': 'nichts, was du brauchst: Notizen, was das Programm getan hat, für die Fehlersuche', 'k_lose_p': 'temporäre Arbeitsdateien der KI aus früheren Sitzungen; schließe zuerst die KI, eine offene Sitzung kann sie noch brauchen', 'k_lose_m': 'die Modelldatei: die KI lädt sie neu herunter, wenn du sie nutzt (oft mehrere GB)', 'k_lose_w': 'was die KI einer Website im Browser gespeichert hat: die Seite will dich evtl. neu anmelden oder neu laden', 'k_lose_s': 'DEINE GESPRÄCHE: frühere Chats und Sitzungen lassen sich in der App nicht mehr öffnen oder fortsetzen', 'k_lose_d': 'die eigene Datenbank des Programms (Verlauf und Einstellungen darin): die App startet wie neu', 'k_lose_c': 'DEINE EINSTELLUNGEN: die App vergisst, wie du sie eingerichtet hast (Regeln, Server, Vorlieben)', 'k_lose_e': 'Erweiterungen, die du installiert hast: installiere sie neu, wenn du sie willst', 'k_lose_b': 'Programmdateien: das Programm läuft evtl. nicht mehr, bis du es neu installierst', 'k_lose_o': 'unbekannt, was das ist: öffne es (O) und sieh es dir an, bevor du es wählst', 'lose_you': 'Du verlierst: {l}', 'lose_head': 'Was du gewählt hast, nach Art, und was du verlierst:', 'lose_warn': '{n} davon ({b}) sind DEINE: Gespräche, Einstellungen oder Daten. Tippe JA nur, wenn du sicher bist.', 'lose_back': 'Alles kommt in den {bin}: bis du ihn leerst, kannst du alles zurücklegen.', 'pk_a_safe': 'A hat nur markiert, was sich selbst neu aufbaut oder temporär ist. VERLAUF, EINSTELLUNGEN usw.: Leertaste auf ihrer Überschrift, mit Absicht.'}, 'pt': {'k_tag_x': 'CACHE', 'k_tag_l': 'LOGS', 'k_tag_p': 'TEMPORÁRIO', 'k_tag_m': 'MODELO', 'k_tag_w': 'DADOS SITE', 'k_tag_s': 'HISTÓRICO', 'k_tag_d': 'BANCO DADOS', 'k_tag_c': 'AJUSTES', 'k_tag_e': 'EXTENSÃO', 'k_tag_b': 'PROGRAMA', 'k_tag_o': 'DESCONHEC.', 'k_tag_r': 'REGISTRO', 'k_lose_x': 'nada de que você precise: o programa refaz sozinho (pode abrir um pouco mais devagar uma vez)', 'k_lose_l': 'nada de que você precise: anotações do que o programa fez, para resolver problemas', 'k_lose_p': 'arquivos de trabalho temporários da IA de sessões passadas; feche antes a IA, uma sessão aberta ainda pode usá-los', 'k_lose_m': 'o arquivo do modelo: a IA baixa de novo quando você usar (muitas vezes vários GB)', 'k_lose_w': 'o que a IA de um site guardou no navegador: o site pode pedir para entrar ou baixar de novo', 'k_lose_s': 'SUAS CONVERSAS: chats e sessões anteriores não podem mais ser abertos nem continuados no aplicativo', 'k_lose_d': 'o banco de dados do programa (histórico e ajustes dentro dele): o aplicativo começa como novo', 'k_lose_c': 'SEUS AJUSTES: o aplicativo esquece como você o configurou (regras, servidores, preferências)', 'k_lose_e': 'complementos que você instalou: instale de novo se quiser', 'k_lose_b': 'arquivos do programa: ele pode parar de funcionar até você instalar de novo', 'k_lose_o': 'não se sabe o que é: abra (O) e olhe antes de escolher', 'lose_you': 'Você perde: {l}', 'lose_head': 'O que você escolheu, por tipo, e o que você perde:', 'lose_warn': '{n} deles ({b}) são SEUS: conversas, ajustes ou dados. Digite SIM só se tiver certeza.', 'lose_back': 'Tudo vai para a {bin}: até você esvaziá-la, pode devolver qualquer coisa.', 'pk_a_safe': 'A marcou só o que se refaz sozinho ou é temporário. HISTÓRICO, AJUSTES e afins: Espaço no título deles, de propósito.'}}.items():
    TEXT[_lang].update(_words)

for _lang, _words in {'en': {'k_tag_p': 'SCRATCH', 'k_lose_p': 'scratch: temporary scripts, commands and files the AI made while working; close the AI first, an open session may still use its own', 'held_head': 'SCRATCH kept back: touched lately or its session is not archived ({n}) - only on purpose', 'held_note': 'Close the AI (or archive that session) before you choose it: a session still running loses its temporary files. Not marked by A.'}, 'ro': {'k_tag_p': 'SCRATCH', 'k_lose_p': 'scratch: scripturi, comenzi și fișiere temporare făcute de AI în timp ce lucra; închide întâi AI-ul, o sesiune deschisă le poate folosi încă', 'held_head': 'SCRATCH ținut deoparte: atins de curând sau sesiunea lui nu e arhivată ({n}) - doar cu bună știință', 'held_note': 'Închide AI-ul (sau arhivează sesiunea) înainte să-l alegi: o sesiune care încă merge își pierde fișierele temporare. A nu le bifează.'}, 'es': {'k_tag_p': 'SCRATCH', 'k_lose_p': 'scratch: scripts, comandos y archivos temporales que hizo la IA mientras trabajaba; cierra antes la IA, una sesión abierta aún puede usarlos', 'held_head': 'SCRATCH apartado: tocado hace poco o su sesión no está archivada ({n}) - solo a propósito', 'held_note': 'Cierra la IA (o archiva esa sesión) antes de elegirlo: una sesión que sigue abierta pierde sus archivos temporales. A no los marca.'}, 'it': {'k_tag_p': 'SCRATCH', 'k_lose_p': "scratch: script, comandi e file temporanei creati dall'IA mentre lavorava; chiudi prima l'IA, una sessione aperta può usarli ancora", 'held_head': 'SCRATCH tenuto da parte: toccato di recente o la sua sessione non è archiviata ({n}) - solo apposta', 'held_note': "Chiudi l'IA (o archivia quella sessione) prima di sceglierlo: una sessione ancora aperta perde i suoi file temporanei. A non li segna."}, 'fr': {'k_tag_p': 'SCRATCH', 'k_lose_p': "scratch : scripts, commandes et fichiers temporaires créés par l'IA pendant son travail ; fermez d'abord l'IA, une session ouverte peut encore s'en servir", 'held_head': "SCRATCH mis de côté : touché récemment ou sa session n'est pas archivée ({n}) - seulement exprès", 'held_note': "Fermez l'IA (ou archivez cette session) avant de le choisir : une session encore ouverte perd ses fichiers temporaires. A ne les coche pas."}, 'de': {'k_tag_p': 'SCRATCH', 'k_lose_p': 'Scratch: temporäre Skripte, Befehle und Dateien, die die KI beim Arbeiten angelegt hat; schließe zuerst die KI, eine offene Sitzung kann sie noch brauchen', 'held_head': 'SCRATCH zurückgehalten: kürzlich berührt oder Sitzung nicht archiviert ({n}) - nur mit Absicht', 'held_note': 'Schließe die KI (oder archiviere die Sitzung), bevor du es wählst: eine noch laufende Sitzung verliert ihre temporären Dateien. A markiert sie nicht.'}, 'pt': {'k_tag_p': 'SCRATCH', 'k_lose_p': 'scratch: scripts, comandos e arquivos temporários que a IA criou enquanto trabalhava; feche antes a IA, uma sessão aberta ainda pode usá-los', 'held_head': 'SCRATCH guardado: mexido há pouco ou a sessão não está arquivada ({n}) - só de propósito', 'held_note': 'Feche a IA (ou arquive essa sessão) antes de escolher: uma sessão ainda aberta perde seus arquivos temporários. A não os marca.'}}.items():
    TEXT[_lang].update(_words)

# fresh start before a capture (choice 9)
for _lang, _words in {'en': {'m9': 'Before a capture', 'd9': 'fresh start before Fieldkit records a long job: old chats, scratch, tool output, logs and\ncaches of every AI tool MOVE into one folder on your Desktop (not the bin); one double-click puts it all back', 'cap_head': 'FRESH START BEFORE A CAPTURE: everything chosen moves into a new folder on your Desktop', 'cap_why': 'Not the Recycle Bin: it holds only a few percent of the drive and silently drops the oldest items for good when it is full.', 'cap_open': 'The Claude app still lists {n} sessions (not archived): {f}. Archive them in the app first; their files are shown in red and move only if you mark them.', 'cap_list': 'Before a capture: {n} places, {b}', 'cap_held_head': 'ARCHIVE IN THE APP FIRST: places of sessions the Claude app still lists ({n}) - only on purpose', 'cap_held_note': 'Archive that session in the Claude app before you choose it: an open session can break. Not marked by A.', 'cap_would': '{n} places, {b}, would move into a new folder in {f}', 'cap_yes': 'Type YES to move them into the folder on your Desktop: ', 'cap_moving': 'Moving into the archive folder', 'cap_done': 'Moved {n} places ({b}) into {f}. {s} stayed where they were (see the log).', 'cap_undo': 'To put everything back: double-click {f}', 'cap_marker': 'Capture start written: {f}', 'cap_script': 'PUT EVERYTHING BACK', 'cap_back_done': 'Put back {n} places. {s} stayed in the archive because something new is in their place now: {f}', 'cap_back_none': 'No archive list (MANIFEST.tsv) in {f}', 'cap_readme_name': 'READ ME FIRST', 'cap_readme': 'AI history moved here on {d}, before a capture.\n\nNothing was deleted. Every chat, scratch file, tool output, log and cache that was chosen is here,\nunder files\\, in the same folders as before. MANIFEST.tsv lists each one: size, where it was, where it is now.\n\nLook through it. Keep what you need, put the rest in the Recycle Bin yourself when you are sure.\nTo put EVERYTHING back where it was: double-click {f}. Something new in its old place is never overwritten.\nCAPTURE-START.txt says when the capture began.', 'r_live': 'a live session you keep (Zero): listed, never offered', 'r_distilled': "Fieldkit's distilled knowledge (tools, cards, signatures, registry): kept"}, 'ro': {'m9': 'Înainte de captură', 'd9': 'start curat înainte ca Fieldkit să înregistreze o muncă lungă: conversații vechi, scratch,\nrezultate, jurnale și cache ale tuturor AI-urilor se MUTĂ într-un folder pe Desktop (nu în coș); un dublu-clic le pune la loc', 'cap_head': 'START CURAT ÎNAINTE DE CAPTURĂ: tot ce alegi se mută într-un folder nou pe Desktop', 'cap_why': 'Nu în Coșul de gunoi: are loc doar pentru câteva procente din disc și, când e plin, șterge pe tăcute și definitiv cele mai vechi lucruri.', 'cap_open': 'Aplicația Claude încă afișează {n} sesiuni (nearhivate): {f}. Arhivează-le întâi în aplicație; fișierele lor apar cu roșu și se mută doar dacă le bifezi.', 'cap_list': 'Înainte de captură: {n} locuri, {b}', 'cap_held_head': 'ARHIVEAZĂ ÎNTÂI ÎN APLICAȚIE: locuri ale sesiunilor pe care aplicația Claude încă le afișează ({n}) - doar cu bună știință', 'cap_held_note': 'Arhivează sesiunea în aplicația Claude înainte să o alegi: o sesiune deschisă se poate strica. A nu le bifează.', 'cap_would': '{n} locuri, {b}, s-ar muta într-un folder nou în {f}', 'cap_yes': 'Scrie DA ca să le muți în folderul de pe Desktop: ', 'cap_moving': 'Mut în folderul de arhivă', 'cap_done': 'Am mutat {n} locuri ({b}) în {f}. {s} au rămas pe loc (vezi jurnalul).', 'cap_undo': 'Ca să pui totul la loc: dublu-clic pe {f}', 'cap_marker': 'Începutul capturii e scris în: {f}', 'cap_script': 'PUNE TOT LA LOC', 'cap_back_done': 'Am pus la loc {n} locuri. {s} au rămas în arhivă, pentru că acum e ceva nou în locul lor: {f}', 'cap_back_none': 'Nu există lista arhivei (MANIFEST.tsv) în {f}', 'cap_readme_name': 'CITEȘTE-MĂ', 'cap_readme': 'Istoricul AI a fost mutat aici pe {d}, înainte de o captură.\n\nNu s-a șters nimic. Fiecare conversație, fișier scratch, rezultat, jurnal și cache ales e aici,\nîn files\\, în aceleași foldere ca înainte. MANIFEST.tsv le arată pe fiecare: mărimea, unde era, unde e acum.\n\nUită-te prin ele. Păstrează ce-ți trebuie; restul pune-l tu în Coșul de gunoi când ești sigur.\nCa să pui TOTUL la loc: dublu-clic pe {f}. Ce e nou în locul vechi nu e niciodată suprascris.\nCAPTURE-START.txt spune când a început captura.', 'r_live': 'o sesiune activă pe care o păstrezi (Zero): afișată, niciodată oferită', 'r_distilled': 'cunoștințele distilate ale Fieldkit (unelte, carduri, semnături, registru): păstrate'}, 'es': {'m9': 'Antes de una captura', 'd9': 'empezar de cero antes de que Fieldkit grabe un trabajo largo: chats viejos, scratch,\nresultados, registros y cachés de cada IA se MUEVEN a una carpeta del Escritorio (no a la papelera); un doble clic lo devuelve todo', 'cap_head': 'EMPEZAR DE CERO ANTES DE UNA CAPTURA: todo lo elegido se mueve a una carpeta nueva del Escritorio', 'cap_why': 'No a la Papelera: solo cabe un pequeño porcentaje del disco y, cuando se llena, borra para siempre y sin aviso lo más antiguo.', 'cap_open': 'La app de Claude aún muestra {n} sesiones (sin archivar): {f}. Archívalas primero en la app; sus archivos salen en rojo y solo se mueven si los marcas.', 'cap_list': 'Antes de una captura: {n} lugares, {b}', 'cap_held_head': 'ARCHIVA PRIMERO EN LA APP: lugares de sesiones que la app de Claude aún muestra ({n}) - solo a propósito', 'cap_held_note': 'Archiva esa sesión en la app de Claude antes de elegirla: una sesión abierta puede romperse. A no las marca.', 'cap_would': '{n} lugares, {b}, se moverían a una carpeta nueva en {f}', 'cap_yes': 'Escribe SÍ para moverlos a la carpeta del Escritorio: ', 'cap_moving': 'Moviendo a la carpeta de archivo', 'cap_done': 'Movidos {n} lugares ({b}) a {f}. {s} se quedaron donde estaban (mira el registro).', 'cap_undo': 'Para devolverlo todo: doble clic en {f}', 'cap_marker': 'Inicio de la captura escrito en: {f}', 'cap_script': 'DEVOLVER TODO', 'cap_back_done': 'Devueltos {n} lugares. {s} se quedaron en el archivo porque ahora hay algo nuevo en su sitio: {f}', 'cap_back_none': 'No hay lista del archivo (MANIFEST.tsv) en {f}', 'cap_readme_name': 'LEEME PRIMERO', 'cap_readme': 'Historial de IA movido aquí el {d}, antes de una captura.\n\nNo se borró nada. Cada chat, archivo scratch, resultado, registro y caché elegido está aquí,\nen files\\, en las mismas carpetas que antes. MANIFEST.tsv los lista: tamaño, dónde estaba, dónde está ahora.\n\nRevísalo. Quédate con lo que necesites y manda tú el resto a la Papelera cuando estés seguro.\nPara devolver TODO a su sitio: doble clic en {f}. Nunca se sobrescribe algo nuevo en el sitio antiguo.\nCAPTURE-START.txt dice cuándo empezó la captura.', 'r_live': 'una sesión activa que conservas (Zero): se muestra, nunca se ofrece', 'r_distilled': 'el conocimiento destilado de Fieldkit (herramientas, fichas, firmas, registro): se conserva'}, 'it': {'m9': 'Prima di una cattura', 'd9': 'ripartire da zero prima che Fieldkit registri un lavoro lungo: chat vecchie, scratch,\nrisultati, log e cache di ogni IA vengono SPOSTATI in una cartella sul Desktop (non nel cestino); un doppio clic rimette tutto', 'cap_head': 'RIPARTIRE DA ZERO PRIMA DI UNA CATTURA: tutto ciò che scegli va in una cartella nuova sul Desktop', 'cap_why': 'Non nel Cestino: contiene solo una piccola percentuale del disco e, quando è pieno, cancella per sempre e in silenzio le cose più vecchie.', 'cap_open': "L'app Claude mostra ancora {n} sessioni (non archiviate): {f}. Archiviale prima nell'app; i loro file sono in rosso e si spostano solo se li segni.", 'cap_list': 'Prima di una cattura: {n} posti, {b}', 'cap_held_head': "ARCHIVIA PRIMA NELL'APP: posti di sessioni che l'app Claude mostra ancora ({n}) - solo apposta", 'cap_held_note': "Archivia quella sessione nell'app Claude prima di sceglierla: una sessione aperta può rompersi. A non le segna.", 'cap_would': '{n} posti, {b}, verrebbero spostati in una cartella nuova in {f}', 'cap_yes': 'Scrivi SÌ per spostarli nella cartella sul Desktop: ', 'cap_moving': 'Sposto nella cartella di archivio', 'cap_done': "Spostati {n} posti ({b}) in {f}. {s} sono rimasti dov'erano (vedi il log).", 'cap_undo': 'Per rimettere tutto a posto: doppio clic su {f}', 'cap_marker': 'Inizio della cattura scritto in: {f}', 'cap_script': 'RIMETTI TUTTO A POSTO', 'cap_back_done': "Rimessi a posto {n} posti. {s} sono rimasti nell'archivio perché ora c'è qualcosa di nuovo al loro posto: {f}", 'cap_back_none': "Nessun elenco dell'archivio (MANIFEST.tsv) in {f}", 'cap_readme_name': 'LEGGIMI PRIMA', 'cap_readme': "Cronologia IA spostata qui il {d}, prima di una cattura.\n\nNon è stato cancellato nulla. Ogni chat, file scratch, risultato, log e cache scelto è qui,\nin files\\, nelle stesse cartelle di prima. MANIFEST.tsv li elenca: dimensione, dov'era, dov'è ora.\n\nDai un'occhiata. Tieni ciò che ti serve, il resto mettilo tu nel Cestino quando sei sicuro.\nPer rimettere TUTTO a posto: doppio clic su {f}. Qualcosa di nuovo al vecchio posto non viene mai sovrascritto.\nCAPTURE-START.txt dice quando è iniziata la cattura.", 'r_live': 'una sessione attiva che tieni (Zero): mostrata, mai offerta', 'r_distilled': 'la conoscenza distillata di Fieldkit (strumenti, schede, firme, registro): tenuta'}, 'fr': {'m9': 'Avant une capture', 'd9': 'repartir à zéro avant que Fieldkit enregistre un long travail : vieux chats, scratch,\nrésultats, journaux et caches de chaque IA sont DÉPLACÉS dans un dossier du Bureau (pas la corbeille) ; un double-clic remet tout', 'cap_head': 'REPARTIR À ZÉRO AVANT UNE CAPTURE : tout ce que vous choisissez va dans un nouveau dossier du Bureau', 'cap_why': 'Pas la Corbeille : elle ne contient que quelques pour cent du disque et, une fois pleine, efface pour de bon et sans rien dire les éléments les plus anciens.', 'cap_open': "L'app Claude affiche encore {n} sessions (non archivées) : {f}. Archivez-les d'abord dans l'app ; leurs fichiers sont en rouge et ne bougent que si vous les cochez.", 'cap_list': 'Avant une capture : {n} endroits, {b}', 'cap_held_head': "ARCHIVER D'ABORD DANS L'APP : endroits de sessions que l'app Claude affiche encore ({n}) - seulement exprès", 'cap_held_note': "Archivez cette session dans l'app Claude avant de la choisir : une session ouverte peut casser. A ne les coche pas.", 'cap_would': '{n} endroits, {b}, iraient dans un nouveau dossier de {f}', 'cap_yes': 'Tapez OUI pour les déplacer dans le dossier du Bureau : ', 'cap_moving': "Déplacement vers le dossier d'archive", 'cap_done': '{n} endroits ({b}) déplacés dans {f}. {s} sont restés en place (voir le journal).', 'cap_undo': 'Pour tout remettre : double-cliquez sur {f}', 'cap_marker': 'Début de la capture écrit dans : {f}', 'cap_script': 'TOUT REMETTRE', 'cap_back_done': "{n} endroits remis en place. {s} sont restés dans l'archive car il y a maintenant quelque chose de nouveau à leur place : {f}", 'cap_back_none': "Aucune liste d'archive (MANIFEST.tsv) dans {f}", 'cap_readme_name': "LISEZ-MOI D'ABORD", 'cap_readme': "Historique IA déplacé ici le {d}, avant une capture.\n\nRien n'a été effacé. Chaque chat, fichier scratch, résultat, journal et cache choisi est ici,\ndans files\\, dans les mêmes dossiers qu'avant. MANIFEST.tsv les liste : taille, où il était, où il est maintenant.\n\nParcourez-le. Gardez ce qu'il vous faut, mettez vous-même le reste à la Corbeille quand vous êtes sûr.\nPour TOUT remettre en place : double-cliquez sur {f}. Rien de nouveau à l'ancienne place n'est jamais écrasé.\nCAPTURE-START.txt indique quand la capture a commencé.", 'r_live': 'une session active que vous gardez (Zero) : affichée, jamais proposée', 'r_distilled': 'le savoir distillé de Fieldkit (outils, fiches, signatures, registre) : gardé'}, 'de': {'m9': 'Vor einer Aufzeichnung', 'd9': 'frischer Start, bevor Fieldkit eine lange Arbeit aufzeichnet: alte Chats, Scratch,\nErgebnisse, Logs und Caches jeder KI werden in einen Ordner auf dem Desktop VERSCHOBEN (nicht Papierkorb); ein Doppelklick holt alles zurück', 'cap_head': 'FRISCHER START VOR EINER AUFZEICHNUNG: alles Gewählte kommt in einen neuen Ordner auf dem Desktop', 'cap_why': 'Nicht in den Papierkorb: er fasst nur wenige Prozent des Laufwerks und löscht, wenn er voll ist, still und endgültig das Älteste.', 'cap_open': 'Die Claude-App zeigt noch {n} Sitzungen (nicht archiviert): {f}. Archiviere sie zuerst in der App; ihre Dateien sind rot und werden nur verschoben, wenn du sie markierst.', 'cap_list': 'Vor einer Aufzeichnung: {n} Orte, {b}', 'cap_held_head': 'ZUERST IN DER APP ARCHIVIEREN: Orte von Sitzungen, die die Claude-App noch zeigt ({n}) - nur mit Absicht', 'cap_held_note': 'Archiviere die Sitzung in der Claude-App, bevor du sie wählst: eine offene Sitzung kann kaputtgehen. A markiert sie nicht.', 'cap_would': '{n} Orte, {b}, kämen in einen neuen Ordner in {f}', 'cap_yes': 'Tippe JA, um sie in den Ordner auf dem Desktop zu verschieben: ', 'cap_moving': 'Verschiebe in den Archivordner', 'cap_done': '{n} Orte ({b}) nach {f} verschoben. {s} sind geblieben, wo sie waren (siehe Log).', 'cap_undo': 'Um alles zurückzulegen: Doppelklick auf {f}', 'cap_marker': 'Beginn der Aufzeichnung geschrieben: {f}', 'cap_script': 'ALLES ZURUECKLEGEN', 'cap_back_done': '{n} Orte zurückgelegt. {s} blieben im Archiv, weil jetzt etwas Neues an ihrer Stelle ist: {f}', 'cap_back_none': 'Keine Archivliste (MANIFEST.tsv) in {f}', 'cap_readme_name': 'ZUERST LESEN', 'cap_readme': 'KI-Verlauf am {d} hierher verschoben, vor einer Aufzeichnung.\n\nNichts wurde gelöscht. Jeder gewählte Chat, jede Scratch-Datei, jedes Ergebnis, Log und Cache ist hier,\nunter files\\, in denselben Ordnern wie vorher. MANIFEST.tsv listet alles: Größe, wo es war, wo es jetzt ist.\n\nSieh es durch. Behalte, was du brauchst; den Rest legst du selbst in den Papierkorb, wenn du sicher bist.\nUm ALLES zurückzulegen: Doppelklick auf {f}. Etwas Neues am alten Platz wird nie überschrieben.\nCAPTURE-START.txt sagt, wann die Aufzeichnung begann.', 'r_live': 'eine laufende Sitzung, die du behältst (Zero): gezeigt, nie angeboten', 'r_distilled': 'Fieldkits destilliertes Wissen (Werkzeuge, Karten, Signaturen, Register): bleibt'}, 'pt': {'m9': 'Antes de uma captura', 'd9': 'recomeçar do zero antes de o Fieldkit gravar um trabalho longo: chats antigos, scratch,\nresultados, registros e caches de cada IA são MOVIDOS para uma pasta na Área de Trabalho (não a lixeira); um duplo clique devolve tudo', 'cap_head': 'RECOMEÇAR ANTES DE UMA CAPTURA: tudo o que escolher vai para uma pasta nova na Área de Trabalho', 'cap_why': 'Não para a Lixeira: ela guarda só alguns por cento do disco e, quando enche, apaga para sempre e sem aviso o mais antigo.', 'cap_open': 'O app Claude ainda mostra {n} sessões (não arquivadas): {f}. Arquive-as primeiro no app; os arquivos delas aparecem em vermelho e só são movidos se você marcar.', 'cap_list': 'Antes de uma captura: {n} lugares, {b}', 'cap_held_head': 'ARQUIVE PRIMEIRO NO APP: lugares de sessões que o app Claude ainda mostra ({n}) - só de propósito', 'cap_held_note': 'Arquive essa sessão no app Claude antes de escolher: uma sessão aberta pode quebrar. A não as marca.', 'cap_would': '{n} lugares, {b}, iriam para uma pasta nova em {f}', 'cap_yes': 'Digite SIM para movê-los para a pasta na Área de Trabalho: ', 'cap_moving': 'Movendo para a pasta de arquivo', 'cap_done': 'Movidos {n} lugares ({b}) para {f}. {s} ficaram onde estavam (veja o registro).', 'cap_undo': 'Para devolver tudo: duplo clique em {f}', 'cap_marker': 'Início da captura escrito em: {f}', 'cap_script': 'DEVOLVER TUDO', 'cap_back_done': 'Devolvidos {n} lugares. {s} ficaram no arquivo porque agora há algo novo no lugar deles: {f}', 'cap_back_none': 'Nenhuma lista do arquivo (MANIFEST.tsv) em {f}', 'cap_readme_name': 'LEIA PRIMEIRO', 'cap_readme': 'Histórico de IA movido para cá em {d}, antes de uma captura.\n\nNada foi apagado. Cada chat, arquivo scratch, resultado, registro e cache escolhido está aqui,\nem files\\, nas mesmas pastas de antes. MANIFEST.tsv lista cada um: tamanho, onde estava, onde está agora.\n\nDê uma olhada. Guarde o que precisar; o resto mande você mesmo para a Lixeira quando tiver certeza.\nPara devolver TUDO ao lugar: duplo clique em {f}. Algo novo no lugar antigo nunca é sobrescrito.\nCAPTURE-START.txt diz quando a captura começou.', 'r_live': 'uma sessão ativa que você mantém (Zero): mostrada, nunca oferecida', 'r_distilled': 'o conhecimento destilado do Fieldkit (ferramentas, cartões, assinaturas, registro): mantido'}}.items():
    TEXT[_lang].update(_words)
