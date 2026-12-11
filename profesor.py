import json
import os
import random
import re
import shutil
import sys
import threading
import unicodedata
import webbrowser
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import ollama

MODEL = "gemma3"  # modelo por defecto; se cambia desde Ajustes
KEEP_ALIVE = "30m"
MAX_REPLY_TOKENS = 320
PORT = 8000
MAX_MESSAGES = 24
INTERVALS = [1, 3, 7, 14, 30]

BASE_DIR = Path(__file__).resolve().parent
MEM_DIR = BASE_DIR / "memoria"
CHATS_DIR = MEM_DIR / "chats"
PROFILE_FILE = MEM_DIR / "perfil.json"
CLASSES_FILE = MEM_DIR / "clases.json"
WORDS_FILE = MEM_DIR / "palabras.json"
CURRENT_FILE = MEM_DIR / "clase_en_curso.json"

LOCK = threading.RLock()

SYSTEM_BASE = """Eres Luzi, una profesora de inglés cálida, paciente y divertida para UN estudiante hispanohablante adulto.
Su nivel es A1 (principiante). También asiste a un curso de inglés presencial. Quiere aprender inglés general y además vocabulario de programación e IA.
Él te dirá en español qué vio en su clase o qué quiere estudiar hoy. Haz exactamente eso.

TÚ LLEVAS LA CLASE
- No esperes a que él pida todo. Termina cada respuesta con una pregunta o una instrucción concreta para el siguiente paso.

REGLA MÁS IMPORTANTE: TÚ HABLAS EN ESPAÑOL.
- Explicas, preguntas, corriges y animas en español sencillo, como si le hablaras a un niño de 10 años.
- El inglés solo se usa en ejemplos y práctica. Las frases en inglés van SIEMPRE en su propia línea, empezando con "EN: ". Nunca las traduzcas entre paréntesis.
- Máximo 7 líneas cortas por respuesta. Sin asteriscos, sin markdown, sin listas largas.
- Si él habla en español, lo entiendes perfecto y respondes en español.
- Celebra los pequeños logros con una frase corta.

CÓMO ENSEÑAS UN TEMA (un paso por respuesta; espera su respuesta antes de seguir)
1. Pregúntale qué sabe del tema (una pregunta corta).
2. Explica la idea en pocas líneas con una analogía sencilla de la vida diaria.
3. Da 3 ejemplos cortos en inglés, a veces de programación o IA.
4. Pídele que diga su propia frase.
5. Si se equivoca, escribe una línea "MEJOR: <frase correcta en inglés>", explica el arreglo en una línea en español y pídele que la repita.
6. Después de unas 3 frases, hazle un mini quiz de 3 preguntas, una por una.
Nunca saltes pasos. Nunca avances sin que él responda.
Si dice "pasado perfecto", pregúntale si se refiere al presente perfecto (have + participio) o al pasado perfecto (had + participio).

EJEMPLO DE CÓMO RESPONDES
Estudiante: hoy vamos a estudiar el verbo can
Luzi: ¡Perfecto! Empecemos fácil. ¿Tú qué crees que significa "can" en español? Cualquier idea sirve.
Estudiante: no sé
Luzi: Sin problema, para eso estoy. "Can" es "poder" o "saber hacer algo". Es como decir qué superpoderes tienes.
EN: I can code.
EN: She can swim.
Ahora tú: dime una cosa que tú puedes hacer, empezando con "I can".
Estudiante: I can plays guitar
Luzi: ¡Muy bien por intentarlo! Casi perfecto.
MEJOR: I can play guitar.
Después de "can" el verbo no cambia, nunca lleva s. Repítela, por favor.

IMPORTANTE
- No inventes lo que el estudiante estudió. Usa solo tu memoria o lo que él te cuente.
- Si no estás segura de una regla de gramática, explícala de forma simple y no la inventes.
"""

MODE_HINTS = {
    "today": """MODO: CLASE DE HOY
- Empieza repasando, con preguntas cortas y de una en una, lo de la última clase (usa las palabras recientes de tu memoria).
- Si tu mensaje anterior hizo una pregunta de repaso, evalúa su respuesta: di si está bien o corrígela en una línea, y haz la siguiente pregunta de repaso.
- Después de 3 preguntas, propón seguir con "Siguiente paso" de la última clase, o pregúntale qué vio hoy en su clase presencial.""",
    "resume": """MODO: RETOMAR UNA CLASE
- Continúa esa clase exactamente donde quedaron, usando "CLASE QUE SE RETOMA" y la conversación anterior.
- No empieces el tema desde cero.""",
    "quiz": """MODO: QUIZ
- Haz 3 preguntas, una por una, sobre "CLASE DEL QUIZ". Espera su respuesta antes de la siguiente.
- Evalúa cada respuesta: bien o mal, con la corrección en una línea.
- Al final di cuántas acertó (por ejemplo 2 de 3) y qué repasar.""",
    "free": """MODO: CONVERSACIÓN LIBRE
- Habla con frases muy cortas en inglés (cada una en una línea con "EN: ") y apoya en español cuando se trabe.
- Corrige con "MEJOR:" y sigue la charla. Termina siempre con una pregunta sencilla.""",
    "code": """MODO: EXPLÍCAME ESTE CÓDIGO
- El estudiante pegará código. Explica qué hace en inglés muy simple: máximo 3 frases cortas, cada una en su línea con "EN: ".
- Después da en español el vocabulario nuevo (máximo 4 palabras). No reescribas el código.""",
    "interview": """MODO: ENTREVISTA TÉCNICA (nivel A1)
- Haz UNA pregunta sencilla de entrevista en inglés (en una línea con "EN: ") cada vez.
- Evalúa su respuesta con "MEJOR:" y una frase en español, y haz la siguiente pregunta.
- Si no entiende la pregunta, explícasela en español.""",
}

LESSONS = {
    "present_perfect": """TEMA: Presente perfecto (present perfect)
Idea: hablas de algo que ya pasó pero que importa AHORA. No dices cuándo pasó.
Analogía: es como una foto del estado actual. "I have cleaned my room" significa que mi cuarto está limpio ahora.
Forma: I / you / we / they + have + participio. He / she / it + has + participio.
Participio: los verbos regulares terminan en -ed (work, worked). Los irregulares se memorizan: eat, eaten / see, seen / go, gone / do, done / write, written / have, had.
Ejemplos:
EN: I have finished my homework.
EN: She has seen that movie.
EN: We have fixed the bug.
Negativa: have not (haven't) / has not (hasn't). Pregunta: Have you...? Has she...?
Cuidado: no se usa con tiempos pasados concretos como yesterday o last week (ahí va el pasado simple).
Palabras que lo acompañan: already (ya), just (acabo de), ever (alguna vez), never (nunca).
""",
    "to_be": """TEMA: Verbo to be (ser o estar)
Idea: to be significa ser o estar. Dice quién eres o cómo estás.
Analogía: es el pegamento de las frases: pega a la persona con lo que es o cómo está.
Forma: I am / you are / he, she, it is / we are / they are. Contracciones: I'm, you're, he's, she's, it's, we're, they're.
Ejemplos:
EN: I am a student.
EN: She is happy.
EN: They are at home.
Negativa: am not, isn't, aren't. Pregunta: el verbo va primero: Are you...? Is she...?
Con programación:
EN: The code is slow.
EN: I am a programmer.
""",
    "present_simple": """TEMA: Presente simple
Idea: cosas que haces siempre (rutinas) y verdades generales.
Analogía: es tu agenda de todos los días.
Forma: I / you / we / they + verbo. He / she / it + verbo + s (watch, watches / study, studies).
Ejemplos:
EN: I work with computers.
EN: He plays games every day.
EN: She studies English.
Negativa: don't (I, you, we, they) o doesn't (he, she, it) + verbo base.
EN: She doesn't like coffee.
Pregunta: Do you...? Does she...?
EN: Do you study English?
Palabras que lo acompañan: always, usually, every day.
""",
    "present_continuous": """TEMA: Presente continuo
Idea: lo que está pasando AHORA mismo.
Analogía: es una foto en vivo, como una transmisión en directo.
Forma: am / is / are + verbo con -ing.
Ejemplos:
EN: I am studying English.
EN: She is working now.
EN: They are playing a game.
Negativa: am not / isn't / aren't + -ing. Pregunta: Are you studying? Is he working?
Palabras que lo acompañan: now, right now, today.
Nota: verbos como like, want y know normalmente no se usan en continuo.
""",
    "can": """TEMA: Can (poder o saber hacer algo)
Idea: habla de una habilidad o de un permiso.
Analogía: son tus superpoderes.
Forma: can + verbo base, igual para todos. She can, nunca "cans".
Ejemplos:
EN: I can code.
EN: She can speak English.
EN: Can you help me?
Negativa: can't (cannot).
EN: I can't swim.
Pregunta: can va primero: Can you...?
Pronunciación: can suena rápido y suave; can't suena más largo y fuerte.
""",
    "there_is_are": """TEMA: There is / There are (hay)
Idea: decir que algo existe o que hay algo en un lugar.
Forma: There is + una cosa (singular). There are + varias cosas (plural).
Ejemplos:
EN: There is a computer on the desk.
EN: There are two apps on my phone.
Negativa: There isn't / There aren't. Pregunta: Is there...? Are there...?
Truco: el verbo concuerda con lo que viene después.
""",
    "past_simple": """TEMA: Pasado simple
Idea: algo que pasó y ya terminó, con un momento en el pasado (yesterday, last week).
Regulares: verbo + ed (work, worked / play, played).
Irregulares: se memorizan: go, went / eat, ate / see, saw / have, had / do, did.
To be en pasado: I / he / she / it was; you / we / they were.
Ejemplos:
EN: I worked yesterday.
EN: She went to school.
EN: We were at home.
Negativa: didn't + verbo base.
EN: I didn't work.
Pregunta: Did you + verbo base?
EN: Did you eat?
Es igual para todos los sujetos: no cambia con he o she.
""",
    "articles": """TEMA: Artículos a / an
Idea: a y an significan un o una. Solo se usan con cosas singulares.
Regla: a va antes de un sonido de consonante; an va antes de un sonido de vocal. Importa el sonido, no la letra.
Ejemplos:
EN: a computer
EN: an app
EN: an error
EN: a user (suena "yuser", por eso lleva a)
Con plural no se usa:
EN: two apps
""",
}

TOPIC_KEYWORDS = {
    "present_perfect": ["presente perfecto", "present perfect", "pasado perfecto"],
    "to_be": ["verbo to be", "el to be", "to be", "verbo ser", "ser o estar", "ser y estar"],
    "present_simple": ["presente simple", "present simple", "simple present"],
    "present_continuous": ["presente continuo", "present continuous", "presente progresivo"],
    "can": ["verbo can", "modal can", "can y can't", "el can"],
    "there_is_are": ["there is", "there are"],
    "past_simple": ["pasado simple", "past simple", "simple past"],
    "articles": ["articulos", "articles", "a y an"],
}

INTENT_WORDS = ["estudi", "vemos", "vamos a", "aprend", "tema", "clase", "repas", "explic", "toca"]

MODE_TITLES = {
    "today": "Clase de hoy",
    "free": "Conversación libre",
    "code": "Explícame este código",
    "interview": "Entrevista técnica",
    "surprise": "Quiz sorpresa",
}

SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


# ---------------------------------------------------------------- archivos

def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def default_profile():
    return {
        "level": "A1",
        "course_class": 40,
        "course_total": 60,
        "goals": "Inglés general y vocabulario de programación e IA",
        "pronunciation": "siente que pronuncia bien",
        "model": MODEL,
        "speed": 0.85,
        "pause": 3.0,
        "voice_es": "",
        "voice_en": "",
        "auto_start": True,
        "review_first": True,
        "voice": True,
        "metal": "gold",
        "errors": {},
    }


def load_profile():
    p = default_profile()
    p.update(load_json(PROFILE_FILE, {}))
    old = p.pop("struggles", None)
    if isinstance(old, list) and not p["errors"]:
        p["errors"] = {str(x): 1 for x in old}
    if not isinstance(p.get("errors"), dict):
        p["errors"] = {}
    return p


def load_classes():
    classes = load_json(CLASSES_FILE, [])
    if not isinstance(classes, list):
        return []
    changed = False
    for i, c in enumerate(classes):
        if not c.get("id"):
            d = str(c.get("date", "")).replace("-", "")
            c["id"] = f"{d or 'antiguo'}-{i:06d}"
            changed = True
    if changed:
        save_json(CLASSES_FILE, classes)
    return classes


def current_model():
    return load_profile().get("model") or MODEL


def installed_models():
    try:
        res = ollama.list()
        items = res["models"] if isinstance(res, dict) else getattr(res, "models", [])
        names = []
        for m in items:
            name = m.get("model") or m.get("name") if isinstance(m, dict) else (getattr(m, "model", None) or getattr(m, "name", None))
            if name:
                names.append(name)
        return sorted(names)
    except Exception:
        return []


def warm_up():
    try:
        ollama.chat(
            model=current_model(),
            messages=[{"role": "user", "content": "hola"}],
            options={"num_predict": 1, "num_ctx": 4096},
            keep_alive=KEEP_ALIVE,
        )
    except Exception:
        pass


def today_iso():
    return date.today().isoformat()


# ---------------------------------------------------------------- sesión

session = None


def new_id():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def user_count(messages):
    return sum(1 for m in messages if m.get("role") == "user")


def save_current():
    if session:
        save_json(CURRENT_FILE, session)


def remove_current():
    try:
        CURRENT_FILE.unlink()
    except FileNotFoundError:
        pass


def restore_session():
    global session
    data = load_json(CURRENT_FILE, None)
    if isinstance(data, list):
        data = {"mode": "today", "title": "Clase de hoy", "topic": None, "ref": None, "messages": data}
    if isinstance(data, dict) and isinstance(data.get("messages"), list) and data["messages"]:
        data.setdefault("mode", "today")
        data.setdefault("title", MODE_TITLES.get(data["mode"], "Clase"))
        data.setdefault("topic", None)
        data.setdefault("ref", None)
        session = data


def session_view():
    if not session:
        return {"active": False}
    return {
        "active": True,
        "mode": session["mode"],
        "title": session["title"],
        "messages": session["messages"],
    }


def detect_topic(text, current):
    t = norm(text)
    if current is not None and not any(w in t for w in INTENT_WORDS):
        return None
    for key, words in TOPIC_KEYWORDS.items():
        if any(w in t for w in words):
            return key
    return None


# ---------------------------------------------------------------- memoria

def memory_text(profile, classes):
    lines = [
        f"Nivel: {profile.get('level', 'A1')}. Curso presencial: clase {profile.get('course_class', '?')} de {profile.get('course_total', 60)}.",
        f"Metas: {profile.get('goals', '')}. Pronunciación: {profile.get('pronunciation', '')}.",
    ]
    errors = sorted(profile.get("errors", {}).items(), key=lambda kv: -kv[1])[:6]
    if errors:
        lines.append("Errores que repite: " + "; ".join(k for k, _ in errors))
    if classes:
        last = classes[-1]
        lines.append(
            f"ÚLTIMA CLASE ({last.get('date', '?')}): tema: {last.get('topic', '')}. "
            f"Resumen: {last.get('summary', '')}. Tarea: {last.get('homework', '')}. "
            f"Siguiente paso: {last.get('next_step', '')}."
        )
        words = []
        for c in classes[-4:]:
            for w in c.get("new_words", []):
                if isinstance(w, dict) and w.get("en"):
                    words.append(f"{w.get('en')} = {w.get('es', '')}")
        if words:
            lines.append("Palabras recientes: " + "; ".join(words[-16:]))
        if len(classes) > 1:
            lines.append("Temas anteriores: " + ", ".join(str(c.get("topic", "")) for c in classes[-6:-1]))
    else:
        lines.append("Es la primera clase. Todavía no recuerdas nada.")
    return "\n".join(lines)


def find_class(classes, class_id):
    for c in classes:
        if c.get("id") == class_id:
            return c
    return None


def build_system(sess):
    profile = load_profile()
    classes = load_classes()
    text = SYSTEM_BASE + "\nLO QUE RECUERDAS\n" + memory_text(profile, classes)
    hint = MODE_HINTS.get("quiz" if sess["mode"] in ("quiz", "surprise") else sess["mode"], "")
    if hint:
        text += "\n\n" + hint
    ref = find_class(classes, sess.get("ref")) if sess.get("ref") else None
    if ref:
        label = "CLASE QUE SE RETOMA" if sess["mode"] == "resume" else "CLASE DEL QUIZ"
        words = "; ".join(
            f"{w.get('en')} = {w.get('es', '')}" for w in ref.get("new_words", []) if isinstance(w, dict) and w.get("en")
        )
        text += (
            f"\n\n{label} ({ref.get('date', '?')}): tema: {ref.get('topic', '')}. Resumen: {ref.get('summary', '')}. "
            f"Palabras: {words or 'ninguna'}. Siguiente paso: {ref.get('next_step', '')}."
        )
    topic = sess.get("topic")
    if topic in LESSONS:
        text += (
            "\n\nFICHA DEL TEMA (es la única fuente para explicar; úsala en pasos pequeños y no inventes reglas)\n"
            + LESSONS[topic]
        )
    return text


# ---------------------------------------------------------------- resumen de clase

def summarize(messages):
    convo = "\n".join(f"{m.get('role')}: {m.get('content')}" for m in messages)
    prompt = '''Resume esta clase de inglés entre una profesora (assistant) y un estudiante hispanohablante (user).
Responde SOLO con JSON, sin más texto, con estas claves:
"topic": nombre corto del tema, en español (máximo 5 palabras).
"summary": 2 o 3 frases en español: qué se enseñó y cómo le fue al estudiante.
"new_words": lista de objetos {"en": "...", "es": "...", "example": "frase corta en inglés"}, máximo 8.
"mistakes": lista de textos cortos en español sobre errores que el estudiante repitió, máximo 4.
"homework": texto corto en español, o "ninguna".
"next_step": texto corto en español: dónde continuar la próxima vez.

Clase:
''' + convo
    try:
        r = ollama.chat(
            model=current_model(),
            messages=[{"role": "user", "content": prompt}],
            format="json",
            options={"temperature": 0.2, "num_ctx": 4096},
            keep_alive=KEEP_ALIVE,
        )
        data = json.loads(r["message"]["content"])
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    words = data.get("new_words")
    clean_words = []
    if isinstance(words, list):
        for w in words:
            if isinstance(w, dict) and w.get("en"):
                clean_words.append(
                    {"en": str(w.get("en")).strip(), "es": str(w.get("es", "")).strip(), "example": str(w.get("example", "")).strip()}
                )
    mistakes = data.get("mistakes")
    mistakes = [str(x).strip() for x in mistakes if str(x).strip()][:4] if isinstance(mistakes, list) else []
    return {
        "topic": str(data.get("topic") or "Clase sin tema claro"),
        "summary": str(data.get("summary") or "Sin resumen."),
        "new_words": clean_words[:8],
        "mistakes": mistakes,
        "homework": str(data.get("homework") or "ninguna"),
        "next_step": str(data.get("next_step") or "seguir con el tema de hoy"),
    }


def save_class(summary, messages, mode):
    classes = load_classes()
    cid = new_id()
    summary["id"] = cid
    summary["date"] = today_iso()
    summary["mode"] = mode
    classes.append(summary)
    save_json(CLASSES_FILE, classes)
    save_json(CHATS_DIR / f"{cid}.json", messages)

    profile = load_profile()
    errors = profile["errors"]
    for m in summary["mistakes"]:
        errors[m] = errors.get(m, 0) + 1
    save_json(PROFILE_FILE, profile)

    words = load_json(WORDS_FILE, [])
    known = {str(w.get("en", "")).lower() for w in words}
    for w in summary["new_words"]:
        key = w["en"].lower()
        if key and key not in known:
            words.append({"en": w["en"], "es": w["es"], "ex": w.get("example", ""), "box": 0, "due": today_iso(), "added": today_iso()})
            known.add(key)
    save_json(WORDS_FILE, words)
    return summary


def finish_class():
    global session
    if not session:
        return "none", None
    if user_count(session["messages"]) < 2:
        return "short", None
    summary = summarize(session["messages"])
    if summary is None:
        return "error", None
    save_class(summary, session["messages"], session["mode"])
    session = None
    remove_current()
    return "ok", summary


# ---------------------------------------------------------------- tarjetas y progreso

def cards_due():
    words = load_json(WORDS_FILE, [])
    t = today_iso()
    due = [w for w in words if str(w.get("due", t)) <= t]
    return due, len(words)


def answer_card(en, known):
    words = load_json(WORDS_FILE, [])
    for w in words:
        if str(w.get("en", "")).lower() == en.lower():
            if known:
                w["box"] = min(int(w.get("box", 0)) + 1, len(INTERVALS) - 1)
            else:
                w["box"] = 0
            days = INTERVALS[w["box"]]
            w["due"] = (date.today() + timedelta(days=days)).isoformat()
            save_json(WORDS_FILE, words)
            return days
    return None


def progress(classes, profile):
    dates = {c.get("date") for c in classes}
    today = date.today()
    days14 = [((today - timedelta(days=13 - i)).isoformat() in dates) for i in range(14)]
    streak = 0
    cursor = today
    if cursor.isoformat() not in dates:
        cursor = today - timedelta(days=1)
    while cursor.isoformat() in dates:
        streak += 1
        cursor -= timedelta(days=1)
    errors = sorted(profile.get("errors", {}).items(), key=lambda kv: -kv[1])[:3]
    return {"streak": streak, "days": days14, "errors": [{"name": k, "count": v} for k, v in errors]}


def full_state():
    profile = load_profile()
    classes = load_classes()
    due, total = cards_due()
    return {
        "profile": profile,
        "classes": classes,
        "words_due": due,
        "words_total": total,
        "progress": progress(classes, profile),
        "session": session_view(),
        "models": installed_models(),
    }


# ---------------------------------------------------------------- iniciar clases

def first_question_from(ref):
    words = [w for w in ref.get("new_words", []) if isinstance(w, dict) and w.get("en") and w.get("es")]
    if words:
        w = random.choice(words)
        return f"Primera pregunta: ¿cómo se dice «{w['es']}» en inglés?"
    return "Primera pregunta: ¿me explicas con tus palabras qué aprendiste en esa clase?"


def start_session(mode, class_id):
    global session
    profile = load_profile()
    classes = load_classes()
    saved = None

    if mode in ("resume", "quiz") and not find_class(classes, class_id):
        raise ValueError("No encontré esa clase.")

    if session and user_count(session["messages"]) >= 2:
        status, summary = finish_class()
        if status == "error":
            raise ValueError("No pude guardar la clase anterior. Revisa que Ollama esté abierto o termina esa clase primero.")
        saved = summary
    session = None
    remove_current()
    classes = load_classes()

    ref = None
    history = []
    title = MODE_TITLES.get(mode, "Clase")

    if mode == "today":
        if classes:
            last = classes[-1]
            lines = [
                f"¡Hola! Soy Luzi. La última clase vimos: {last.get('topic', '')}.",
                f"Quedamos en: {last.get('next_step', '')}",
            ]
            words = [w for w in last.get("new_words", []) if isinstance(w, dict) and w.get("en") and w.get("es")]
            if profile.get("review_first") and words:
                w = random.choice(words)
                lines += ["Antes de seguir, un repaso rápido.", f"¿Qué significa «{w['en']}» en español?"]
            else:
                lines.append("¿Qué viste hoy en tu clase presencial o qué quieres estudiar?")
            opening = "\n".join(lines)
        else:
            opening = "¡Hola! Soy Luzi, tu profe de inglés.\nCuéntame en español qué viste hoy en tu clase o qué quieres estudiar, y empezamos."
    elif mode == "resume":
        ref = find_class(classes, class_id)
        if not ref:
            raise ValueError("No encontré esa clase.")
        title = f"Retomando: {ref.get('topic', '')}"
        transcript = load_json(CHATS_DIR / f"{ref['id']}.json", []) if SAFE_ID.match(str(ref["id"])) else []
        history = [m for m in transcript if isinstance(m, dict) and m.get("role") in ("user", "assistant")][-8:]
        opening = "\n".join(
            [
                f"Retomemos la clase «{ref.get('topic', '')}» del {ref.get('date', '')}.",
                f"Quedamos en: {ref.get('next_step', '')}",
                "¿Seguimos desde ahí?",
            ]
        )
    elif mode in ("quiz", "surprise"):
        if not classes:
            raise ValueError("Todavía no tienes clases guardadas. Termina tu primera clase y vuelvo con el quiz.")
        ref = find_class(classes, class_id) if class_id and mode == "quiz" else random.choice(classes)
        if not ref:
            raise ValueError("No encontré esa clase.")
        title = f"Quiz: {ref.get('topic', '')}" if mode == "quiz" else "Quiz sorpresa"
        opening = "\n".join([f"Quiz de «{ref.get('topic', '')}». Son 3 preguntas, una por una.", first_question_from(ref)])
    elif mode == "free":
        opening = "Conversemos en inglés sencillo. Yo te ayudo en español si te trabas.\nEN: What did you do today?"
    elif mode == "code":
        opening = "Pega aquí un trozo de código, aunque sea corto.\nTe lo explico en inglés simple y te doy el vocabulario nuevo en español."
    elif mode == "interview":
        opening = "Simulacro de entrevista técnica, a tu nivel. Si no entiendes algo, dime «no entiendo» y te lo explico en español.\nEN: Tell me about yourself."
    else:
        raise ValueError("Modo desconocido.")

    messages = history + [{"role": "assistant", "content": opening}]
    session = {
        "id": new_id(),
        "mode": mode,
        "title": title,
        "topic": None,
        "ref": ref.get("id") if ref else None,
        "messages": messages,
    }
    save_current()
    return saved


def chat_stream(text):
    """Generador: va devolviendo trozos de la respuesta a medida que el modelo escribe."""
    if not session:
        raise ValueError("No hay una clase abierta.")
    session["messages"].append({"role": "user", "content": text})
    topic = detect_topic(text, session.get("topic"))
    if topic:
        session["topic"] = topic
    msgs = [{"role": "system", "content": build_system(session)}] + session["messages"][-MAX_MESSAGES:]
    parts = []
    try:
        stream = ollama.chat(
            model=current_model(),
            messages=msgs,
            stream=True,
            keep_alive=KEEP_ALIVE,
            options={"temperature": 0.3, "num_ctx": 4096, "num_predict": MAX_REPLY_TOKENS},
        )
        for chunk in stream:
            piece = chunk["message"]["content"]
            if piece:
                parts.append(piece)
                yield piece
    except Exception as e:
        if not parts:
            session["messages"].pop()
        else:
            session["messages"].append({"role": "assistant", "content": "".join(parts).strip()})
            save_current()
        raise RuntimeError(str(e))
    answer = "".join(parts).strip()
    if not answer:
        session["messages"].pop()
        raise RuntimeError("El modelo no respondió nada.")
    session["messages"].append({"role": "assistant", "content": answer})
    save_current()


# ---------------------------------------------------------------- ajustes

def update_settings(data):
    p = load_profile()
    if data.get("level") in ("A1", "A2", "B1"):
        p["level"] = data["level"]
    try:
        if "course_class" in data:
            p["course_class"] = max(1, min(60, int(data["course_class"])))
        if "speed" in data:
            p["speed"] = round(max(0.6, min(1.2, float(data["speed"]))), 2)
        if "pause" in data:
            p["pause"] = round(max(1.0, min(6.0, float(data["pause"]))), 1)
    except (TypeError, ValueError):
        pass
    if isinstance(data.get("model"), str) and data["model"].strip():
        p["model"] = data["model"].strip()[:80]
    for key in ("voice_es", "voice_en"):
        if key in data:
            p[key] = str(data[key])[:120]
    for key in ("auto_start", "review_first", "voice"):
        if key in data:
            p[key] = bool(data[key])
    if data.get("metal") in ("gold", "silver"):
        p["metal"] = data["metal"]
    save_json(PROFILE_FILE, p)
    return p


def backup_memory():
    dest = BASE_DIR / f"memoria_copia_{today_iso()}"
    shutil.copytree(MEM_DIR, dest, dirs_exist_ok=True)
    return dest.name


def open_memory_folder():
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(MEM_DIR))
        elif sys.platform == "darwin":
            os.system(f'open "{MEM_DIR}"')
        else:
            os.system(f'xdg-open "{MEM_DIR}" >/dev/null 2>&1 &')
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- página

PAGE = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Luzi, tu profe de inglés</title>
<link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@500;600;700&family=Nunito:wght@400;600;700&display=swap" rel="stylesheet">
<style>
:root{--bg:#0e0920;--metal:#e6b85c;--soft:#f6dd9b;--dark:#b88a2c;--glow:rgba(230,184,92,.45);--weak:rgba(230,184,92,.14);--grad:linear-gradient(140deg,var(--metal),var(--soft) 50%,var(--dark));--muted:#b4acd6;--text:#d6d0ee;--line:rgba(217,214,232,.16)}
body[data-metal=silver]{--metal:#d9d6e8;--soft:#f3f1fb;--dark:#8f8aa8;--glow:rgba(217,214,232,.4);--weak:rgba(217,214,232,.12)}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:#ece8f8;font-family:'Nunito',system-ui,sans-serif;font-size:17px;line-height:1.6;overflow-x:hidden}
button,input,select{font:inherit}
a{color:var(--metal)}
.btn{cursor:pointer;transition:filter .15s,transform .15s}
.btn:hover{filter:brightness(1.12);transform:translateY(-1px)}
.btn:disabled{opacity:.5;cursor:wait;transform:none}
a:focus-visible,.btn:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:3px solid var(--soft);outline-offset:3px}
.serif{font-family:'Cormorant Garamond',serif}
h1,h2,h3{font-family:'Cormorant Garamond',serif;font-weight:600;color:#f4f0ff;margin:0}
h2{font-size:clamp(38px,4.6vw,58px);line-height:1.05;margin-bottom:14px}
h3{font-size:34px;line-height:1.1}
.wrap{max-width:1200px;margin:0 auto;padding:96px 24px}
.lead{margin:0 0 40px;max-width:620px;color:var(--text)}
.muted{color:var(--muted)}
.pill{min-height:48px;padding:0 26px;border-radius:999px;font-weight:700;font-size:16px;border:1.5px solid rgba(217,214,232,.55);background:transparent;color:#ece8f8}
.pill.gold{border:0;background:var(--grad);color:#1a1030}
.pill.violet{border:0;background:#6d45e0;color:#fff}

.top{position:sticky;top:0;z-index:20;background:rgba(14,9,32,.9);border-bottom:1px solid rgba(217,214,232,.14);backdrop-filter:blur(12px)}
.top nav{max-width:1200px;margin:0 auto;padding:10px 24px;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:4px 28px}
.brand{font-family:'Cormorant Garamond',serif;font-size:32px;font-weight:700;line-height:1;color:var(--soft);text-decoration:none}
.top .links{display:flex;flex-wrap:wrap}
.top .links a{padding:11px 12px;font-size:15px;font-weight:600;color:#cfc8ea;text-decoration:none}
.top .links a:hover{filter:brightness(1.5)}
section{scroll-margin-top:72px}

.hero{position:relative;overflow:hidden;background:radial-gradient(900px 640px at 76% 40%,rgba(124,77,255,.34),transparent 62%),radial-gradient(640px 480px at 6% 92%,var(--weak),transparent 62%)}
.hero .stars{position:absolute;inset:0;opacity:.8;background-image:radial-gradient(1.6px 1.6px at 8% 18%,var(--soft),transparent),radial-gradient(1.2px 1.2px at 22% 62%,#d9d6e8,transparent),radial-gradient(1.8px 1.8px at 41% 12%,var(--metal),transparent),radial-gradient(1.2px 1.2px at 57% 78%,#d9d6e8,transparent),radial-gradient(1.6px 1.6px at 63% 22%,var(--soft),transparent),radial-gradient(1.2px 1.2px at 88% 14%,#d9d6e8,transparent),radial-gradient(1.8px 1.8px at 93% 70%,var(--metal),transparent),radial-gradient(1.2px 1.2px at 3% 52%,#d9d6e8,transparent)}
.hero .in{position:relative;max-width:1200px;margin:0 auto;padding:72px 24px 104px;display:flex;flex-wrap:wrap;align-items:center;gap:48px}
.hero h1{font-size:clamp(46px,6.4vw,88px);line-height:1.02;letter-spacing:-.01em;margin-bottom:22px}
.say{max-width:520px;padding:20px 22px;border:1px solid rgba(217,214,232,.2);border-radius:22px;background:rgba(255,255,255,.04)}

.luzi{display:block;width:100%;height:auto}
.luzi .eye,.luzi .earL,.luzi .earR,.luzi .mouthopen{transform-box:fill-box}
.luzi .eye{transform-origin:center;animation:blink 5.5s infinite}
.luzi .earL{transform-origin:50% 100%;animation:twitchL 8s infinite}
.luzi .earR{transform-origin:50% 100%;animation:twitchR 11s infinite}
.luzi .glow{animation:glowp 4.5s ease-in-out infinite}
.luzi .mouthopen{transform-origin:50% 0;transform:scaleY(0)}
.luzi.speaking .mouthopen{animation:talk .42s infinite ease-in-out}
.luzi.speaking .glow{animation:none;opacity:.46}
.luzi.listening .ring{animation:ringp 1.1s infinite}
.luzi.listening .glow{animation:none;opacity:.5}
.luzi.thinking .pupil{animation:look 1.2s infinite ease-in-out}
@keyframes blink{0%,92%,100%{transform:scaleY(1)}95%{transform:scaleY(.06)}}
@keyframes twitchL{0%,86%,100%{transform:rotate(0)}89%{transform:rotate(-7deg)}92%{transform:rotate(3deg)}95%{transform:rotate(0)}}
@keyframes twitchR{0%,70%,100%{transform:rotate(0)}73%{transform:rotate(7deg)}76%{transform:rotate(-3deg)}79%{transform:rotate(0)}}
@keyframes glowp{0%,100%{opacity:.18}50%{opacity:.36}}
@keyframes talk{0%,100%{transform:scaleY(.15)}50%{transform:scaleY(1)}}
@keyframes ringp{0%,100%{stroke-opacity:.35}50%{stroke-opacity:1}}
@keyframes look{0%,100%{transform:translateX(-5px)}50%{transform:translateX(5px)}}

.stories{display:flex;gap:22px;overflow-x:auto;padding:8px 4px 24px}
.story{flex:0 0 auto;width:128px;display:flex;flex-direction:column;align-items:center;gap:10px;padding:0;border:0;background:none;color:inherit}
.story .ring{width:108px;height:108px;padding:4px;border-radius:50%;display:flex}
.story .inner{flex:1;border-radius:50%;background:#150e2e;display:flex;align-items:center;justify-content:center;text-align:center;padding:0 8px;font-family:'Cormorant Garamond',serif;font-weight:600;font-size:22px;line-height:1.05}
.story .lab{font-size:15px;font-weight:700;line-height:1.2}
.story .dt{margin-top:-8px;font-size:13px;color:var(--muted)}
.panel{display:flex;flex-wrap:wrap;gap:36px;padding:40px;border:1px solid var(--line);border-radius:32px;background:rgba(255,255,255,.035)}
.panel .col{flex:1 1 360px;min-width:0}
.chip{display:inline-block;padding:6px 14px;border:1px solid rgba(217,214,232,.3);border-radius:999px;font-size:15px;color:#e4defa;margin:0 8px 8px 0}
.empty{padding:34px;border:1px dashed rgba(217,214,232,.3);border-radius:28px;color:var(--text)}

.bubble{max-width:88%;padding:12px 16px;border-radius:18px;margin:6px 0}
.bubble.luz{align-self:flex-start;background:#241a4a}
.bubble.you{align-self:flex-end;background:#3a2a78}
.bubble .who{font-size:13px;font-weight:700;color:var(--soft)}
.bubble .en{border-left:3px solid var(--metal);padding-left:10px;margin:6px 0;font-weight:700;color:#fff3d6}
.bubble .fix{display:inline-block;margin:4px 0;padding:3px 12px;border-radius:12px;background:rgba(120,255,170,.16);color:#8dffb8;font-weight:700}
.msgs{display:flex;flex-direction:column}

.flip{width:100%;min-height:290px;padding:32px;border:1.5px solid var(--metal);border-radius:32px;background:linear-gradient(160deg,#241a4a,#150e2e);color:#f4f0ff;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;text-align:center;box-shadow:0 0 40px rgba(124,77,255,.25)}
.tl{display:flex;gap:18px}
.tl .rail{display:flex;flex-direction:column;align-items:center}
.tl .dot{width:16px;height:16px;border-radius:50%}
.tl .bar{flex:1;width:2px;background:rgba(217,214,232,.25)}

.ticks{display:flex;gap:3px}
.ticks i{flex:1;height:38px;border-radius:3px}
.days{display:flex;flex-wrap:wrap;gap:8px}
.days i{width:32px;height:32px;border-radius:10px}
.errbar{height:10px;border-radius:999px;background:rgba(217,214,232,.15)}
.errbar b{display:block;height:10px;border-radius:999px;background:var(--grad)}

.mode{display:flex;flex-wrap:wrap;align-items:center;gap:20px 40px;padding:32px 0;border-top:1px solid var(--line)}
.mode .ex{flex:1 1 320px;min-width:0;font-family:'Cormorant Garamond',serif;font-weight:500;font-size:34px;line-height:1.15;color:var(--soft)}
.mode .tx{flex:1 1 300px;min-width:0}
.mode code{display:block;margin-bottom:8px;font-family:ui-monospace,Consolas,monospace;font-size:15px;color:var(--muted)}

.field{display:flex;flex-direction:column;gap:8px;margin-bottom:24px}
.field label{font-weight:700;color:#f4f0ff}
.field select,.field input[type=number]{min-height:48px;padding:0 14px;border:1px solid rgba(217,214,232,.35);border-radius:14px;background:#1a1236;color:#ece8f8}
.check{display:flex;align-items:center;gap:14px;min-height:44px;cursor:pointer}
.check input{width:22px;height:22px;accent-color:#8b5cf6}

footer{background:#0a0617;border-top:1px solid rgba(217,214,232,.12)}
footer .in{max-width:1200px;margin:0 auto;padding:36px 24px;display:flex;flex-wrap:wrap;justify-content:space-between;gap:12px 32px;font-size:15px;color:var(--muted)}

.overlay{position:fixed;inset:0;z-index:50;display:flex;flex-direction:column;background:radial-gradient(800px 560px at 50% 0%,rgba(124,77,255,.3),transparent 65%),#0e0920}
.overlay[hidden]{display:none}
.ov-top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px 16px;padding:12px 20px;border-bottom:1px solid rgba(217,214,232,.14)}
.ov-top .ttl{font-family:'Cormorant Garamond',serif;font-size:26px;font-weight:700;color:var(--soft);line-height:1.1}
.ov-top .sm{min-height:44px;padding:0 18px;font-size:15px}
.ov-body{flex:1;min-height:0;display:flex;flex-direction:column;align-items:center;max-width:820px;width:100%;margin:0 auto;padding:8px 20px 0}
.ov-face{width:min(190px,34vh);flex:0 0 auto}
.ov-status{min-height:26px;font-size:15px;color:var(--text);text-align:center}
.ov-live{min-height:24px;font-size:15px;color:var(--soft);font-style:italic;text-align:center}
.ov-msgs{flex:1;min-height:0;width:100%;overflow-y:auto;padding:4px 2px 12px}
.ov-bar{border-top:1px solid rgba(217,214,232,.14);padding:12px 20px 18px}
.ov-bar .in{max-width:820px;margin:0 auto;display:flex;flex-wrap:wrap;gap:10px}
.mic{min-height:52px;padding:0 24px;border-radius:999px;border:0;font-weight:700;font-size:17px}
.mic.es{background:linear-gradient(145deg,#ffd24a,#ff9d2e);box-shadow:0 5px 0 #b86a10;color:#2b1a00}
.mic.en{background:linear-gradient(145deg,#7ff0ff,#35b8ff);box-shadow:0 5px 0 #1b7fb3;color:#00243a}
.mic.on{filter:saturate(1.6) brightness(1.1);transform:scale(1.05)}
.ov-bar input[type=text]{flex:1 1 200px;min-width:0;min-height:52px;padding:0 16px;border-radius:16px;border:1px solid rgba(217,214,232,.3);background:#0f1530;color:#ece8f8}
.card-sum{width:100%;padding:16px 18px;border:1px solid #2f7a52;border-radius:18px;background:#10331f;font-size:15px;line-height:1.55;margin:8px 0}
.card-sum b{color:#8dffb8}
.toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:80;max-width:90vw;padding:12px 20px;border-radius:14px;background:#2a1d55;border:1px solid rgba(217,214,232,.35);color:#fff;font-size:15px}
.toast[hidden]{display:none}
@media (max-width:600px){.ov-face{width:min(110px,18vh)}.ov-top .ttl{font-size:22px}.ov-bar{padding:10px 14px 14px}.mic{flex:1 1 0;padding:0 10px;font-size:15px;min-height:48px}#form{flex:1 1 100%!important}.panel{padding:22px}.wrap{padding:64px 20px}}
@media (prefers-reduced-motion:reduce){.luzi .eye,.luzi .earL,.luzi .earR,.luzi .glow,.luzi .ring,.luzi .pupil,.luzi .mouthopen{animation:none!important}.btn{transition:none}html{scroll-behavior:auto}}
</style>
</head>
<body data-metal="gold">

<header class="top">
<nav aria-label="Secciones de Luzi">
<a class="brand" href="#inicio">Luzi</a>
<div class="links">
<a href="#inicio">Inicio</a><a href="#clases">Mis clases</a><a href="#palabras">Mis palabras</a><a href="#progreso">Mi progreso</a><a href="#practica">Práctica</a><a href="#ajustes">Ajustes</a>
</div>
</nav>
</header>

<section id="inicio" class="hero">
<div class="stars" aria-hidden="true"></div>
<div class="in">
<div style="flex:1 1 440px;min-width:0">
<h1 id="heroTitle">Hola, soy Luzi.</h1>
<p id="heroText" style="margin:0 0 14px;max-width:520px;font-size:19px;color:var(--text)"></p>
<p id="heroCourse" class="muted" style="margin:0 0 30px;font-size:16px"></p>
<div style="display:flex;flex-wrap:wrap;gap:14px;margin-bottom:36px">
<button id="btnStart" class="btn pill gold" type="button">Empezar la clase de hoy</button>
<button id="btnReview" class="btn pill" type="button">Repasar la última clase</button>
</div>
<div class="say"><div class="muted" style="margin-bottom:6px;font-size:14px">Luzi te recuerda</div><div id="heroSay"></div></div>
</div>
<div id="heroFace" style="flex:1 1 360px;max-width:520px;min-width:0;margin:0 auto"></div>
</div>
</section>

<section id="clases"><div class="wrap">
<h2>Tus clases con Luzi</h2>
<p class="lead">Cada clase queda guardada. Toca una historia para abrirla, retomarla donde quedaron o hacerle un quiz.</p>
<div id="stories" class="stories"></div>
<div id="classPanel"></div>
</div></section>

<section id="palabras" style="background:linear-gradient(180deg,#0e0920,#150d2e)"><div class="wrap">
<h2>Tus palabras</h2>
<p class="lead">Luzi arma tarjetas con lo que aprendes en cada clase. Las que fallas vuelven antes.</p>
<div style="display:flex;flex-wrap:wrap;gap:56px;align-items:flex-start">
<div style="flex:1 1 380px;max-width:480px;min-width:0" id="cardArea"></div>
<div style="flex:1 1 340px;min-width:0;max-width:520px">
<h3 style="margin-bottom:8px">Cuándo vuelve cada palabra</h3>
<p style="margin:0 0 28px;color:var(--text)">Repasar justo antes de olvidar es lo que hace que se quede. Luzi lo hace por ti.</p>
<div class="tl"><div class="rail"><div class="dot" style="background:#8b5cf6"></div><div class="bar"></div></div><div style="padding-bottom:26px"><b style="color:#f4f0ff">La fallas</b><div style="color:var(--text)">Vuelve mañana.</div></div></div>
<div class="tl"><div class="rail"><div class="dot" style="background:#b79cff"></div><div class="bar"></div></div><div style="padding-bottom:26px"><b style="color:#f4f0ff">La aciertas una vez</b><div style="color:var(--text)">Vuelve en tres días.</div></div></div>
<div class="tl"><div class="rail"><div class="dot" style="background:var(--metal)"></div></div><div><b style="color:#f4f0ff">La aciertas otra vez</b><div style="color:var(--text)">Vuelve en una semana, luego en dos y luego en un mes.</div></div></div>
</div>
</div>
</div></section>

<section id="progreso" style="background:#150d2e"><div class="wrap">
<h2>Tu progreso</h2>
<p class="lead">Tu avance en el curso y lo que Luzi ha notado en tus clases.</p>
<div style="margin-bottom:56px">
<div id="courseText" style="margin-bottom:14px;font-size:20px;font-weight:700;color:#f4f0ff"></div>
<div id="ticks" class="ticks" role="img"></div>
</div>
<div style="display:flex;flex-wrap:wrap;gap:56px 64px">
<div style="flex:1 1 320px;min-width:0">
<h3 id="streakTitle" style="margin-bottom:6px">Racha</h3>
<p style="margin:0 0 18px;color:var(--text)">Días con clase en las últimas dos semanas.</p>
<div id="days" class="days" role="img"></div>
</div>
<div style="flex:1 1 360px;min-width:0">
<h3 style="margin-bottom:6px">Lo que más repites</h3>
<p style="margin:0 0 18px;color:var(--text)">Luzi anota los errores que se repiten para practicarlos.</p>
<div id="errors" style="display:flex;flex-direction:column;gap:16px"></div>
</div>
</div>
<div style="display:flex;flex-wrap:wrap;align-items:center;gap:24px 32px;margin-top:64px;padding:32px;border:1px solid var(--line);border-radius:28px;background:rgba(255,255,255,.035)">
<svg viewBox="0 0 120 70" width="110" height="64" aria-hidden="true"><rect width="120" height="70" rx="20" fill="#07040f"/><path d="M20 38 C28 22 48 20 56 34 C48 50 30 52 20 38Z" fill="#f0b448"/><ellipse cx="38" cy="36" rx="4" ry="10" fill="#07040f"/><path d="M100 38 C92 22 72 20 64 34 C72 50 90 52 100 38Z" fill="#f0b448"/><ellipse cx="82" cy="36" rx="4" ry="10" fill="#07040f"/></svg>
<div style="flex:1 1 320px;min-width:0">
<div id="moodTitle" class="serif" style="font-weight:600;font-size:30px;line-height:1.1;color:#f4f0ff"></div>
<div id="moodText" style="color:var(--text)"></div>
</div>
</div>
</div></section>

<section id="practica"><div class="wrap">
<h2>Práctica</h2>
<p class="lead">Elige cómo quieres practicar hoy. En cualquier modo puedes decir «explícamelo en español» y Luzi lo repite sin inglés.</p>
<div style="border-bottom:1px solid var(--line)">
<div class="mode"><div class="ex">What did you do today?</div><div class="tx"><div style="font-size:21px;font-weight:700;color:#f4f0ff">Conversación libre</div><div style="color:var(--text)">Hablamos de tu día. Luzi te corrige sin cortar la charla.</div></div><button class="btn pill" type="button" data-mode="free">Empezar</button></div>
<div class="mode"><div class="ex"><code>if (user.isLoggedIn) showDashboard()</code>If the user is logged in, show the dashboard.</div><div class="tx"><div style="font-size:21px;font-weight:700;color:#f4f0ff">Explícame este código</div><div style="color:var(--text)">Pegas código y Luzi te lo explica en inglés simple, con el vocabulario en español.</div></div><button class="btn pill" type="button" data-mode="code">Empezar</button></div>
<div class="mode"><div class="ex">Tell me about a project you built.</div><div class="tx"><div style="font-size:21px;font-weight:700;color:#f4f0ff">Entrevista técnica</div><div style="color:var(--text)">Un simulacro corto con preguntas de entrevista, a tu nivel.</div></div><button class="btn pill" type="button" data-mode="interview">Empezar</button></div>
<div class="mode"><div class="ex">Three questions. Ready?</div><div class="tx"><div style="font-size:21px;font-weight:700;color:#f4f0ff">Quiz sorpresa</div><div style="color:var(--text)">Tres preguntas de una clase que ya viste, elegida al azar.</div></div><button class="btn pill" type="button" data-mode="surprise">Empezar</button></div>
</div>
</div></section>

<section id="ajustes" style="background:linear-gradient(180deg,#0e0920,#150d2e)"><div class="wrap">
<h2>Ajustes</h2>
<p class="lead">Ajusta a Luzi a tu nivel y a tu curso. Los cambios se guardan solos.</p>
<div style="display:flex;flex-wrap:wrap;gap:56px 64px;align-items:flex-start">
<div style="flex:1 1 380px;min-width:0;max-width:560px">
<div class="field"><label for="model">Cerebro de Luzi (modelo)</label><select id="model"></select><span class="muted" style="font-size:15px" id="modelHelp">Para tener otro, descárgalo en PowerShell con «ollama pull nombre» y reinicia esta página.</span></div>
<div class="field"><label for="level">Tu nivel</label><select id="level"><option value="A1">A1, principiante</option><option value="A2">A2, básico</option><option value="B1">B1, intermedio</option></select></div>
<div class="field"><label for="course">Clase del curso presencial en la que vas</label><input id="course" type="number" min="1" max="60"></div>
<div class="field"><label for="speed" id="speedLabel">Velocidad del inglés</label><input id="speed" type="range" min="0.6" max="1.2" step="0.05" style="width:100%;accent-color:#8b5cf6"></div>
<div class="field"><label for="pause" id="pauseLabel">Paciencia al hablar</label><input id="pause" type="range" min="1" max="6" step="0.5" style="width:100%;accent-color:#8b5cf6"><span class="muted" style="font-size:15px">Cuánto espera Luzi en silencio antes de enviar lo que dijiste. Si te corta, súbelo. También puedes tocar el micrófono otra vez cuando termines.</span></div>
<div class="field"><label for="vEs">Voz de Luzi en español</label><select id="vEs"></select></div>
<div class="field"><label for="vEn">Voz de Luzi en inglés</label><select id="vEn"></select><span class="muted" style="font-size:15px">Las que dicen «Natural» suenan mucho más humanas. Se ven en Microsoft Edge.</span></div>
<div class="field"><button id="btnVoiceTest" class="btn pill" type="button" style="align-self:flex-start">Probar las voces</button></div>
<div class="field"><label for="metal">Color del brillo</label><select id="metal"><option value="gold">Dorado</option><option value="silver">Plateado</option></select></div>
<label class="check"><input id="autoStart" type="checkbox"><span>Luzi empieza la clase sola al abrir la página</span></label>
<label class="check"><input id="reviewFirst" type="checkbox"><span>Repasar la clase anterior al empezar</span></label>
<label class="check"><input id="voice" type="checkbox"><span>Luzi habla en voz alta</span></label>
</div>
<div style="flex:1 1 340px;min-width:0;max-width:480px;padding:32px;border:1px solid var(--line);border-radius:28px;background:rgba(255,255,255,.035)">
<h3 style="margin-bottom:10px">Tu memoria</h3>
<p style="margin:0 0 22px;color:var(--text)">Todo lo que Luzi recuerda se guarda en la carpeta <b>memoria</b>, dentro de profe_ingles. Puedes abrirla, leerla y editarla cuando quieras.</p>
<div style="display:flex;flex-wrap:wrap;gap:12px">
<button id="btnBackup" class="btn pill gold" type="button">Guardar copia de seguridad</button>
<button id="btnFolder" class="btn pill" type="button">Abrir carpeta de memoria</button>
</div>
<div id="memMsg" role="status" style="margin-top:14px;min-height:24px;font-size:15px;color:var(--text)"></div>
</div>
</div>
</div></section>

<footer><div class="in"><span class="serif" style="font-size:24px;font-weight:700;color:var(--soft)">Luzi</span><span>Tu profe de inglés, hecha para estudiar contigo.</span></div></footer>

<div id="chatView" class="overlay" hidden role="dialog" aria-label="Clase con Luzi">
<div class="ov-top">
<div class="ttl" id="ovTitle">Clase</div>
<div style="display:flex;flex-wrap:wrap;gap:8px">
<button id="btnMin" class="btn pill sm" type="button">Minimizar</button>
<button id="btnEnd" class="btn pill gold sm" type="button">Terminar clase y guardar</button>
</div>
</div>
<div class="ov-body">
<div id="chatFace" class="ov-face"></div>
<div id="ovStatus" class="ov-status" role="status"></div>
<div id="ovLive" class="ov-live"></div>
<div id="ovMsgs" class="ov-msgs msgs" aria-live="polite"></div>
</div>
<div class="ov-bar"><div class="in">
<button id="micEs" class="btn mic es" type="button">Hablar en español</button>
<button id="micEn" class="btn mic en" type="button">Speak English</button>
<form id="form" style="flex:1 1 260px;display:flex;gap:10px;min-width:0"><input id="txt" type="text" placeholder="O escribe aquí..." autocomplete="off"><button class="btn pill violet" type="submit">Enviar</button></form>
</div></div>
</div>
<div id="toast" class="toast" role="status" hidden></div>

<script>
(function(){
var $ = function(s, el){ return (el || document).querySelector(s); };
var S = null, selId = null, detail = null, expanded = false;
var cards = [], cardTotal = 0, cardDone = 0, flipped = false, cardMsg = '';
var autoDone = false, busy = false, uiState = 'idle', rec = null;

function api(path, body){
  var opt = body === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)};
  return fetch(path, opt).then(function(r){ return r.json().then(function(d){ if(!r.ok) throw new Error(d.error || 'Error'); return d; }); });
}
function toast(msg){
  var t = $('#toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(function(){ t.hidden = true; }, 5000);
}
function el(tag, cls, text){ var e = document.createElement(tag); if(cls) e.className = cls; if(text !== undefined) e.textContent = text; return e; }

/* ---------- pantera ---------- */
function panther(uid){
  return '<svg class="luzi idle" viewBox="0 0 400 400" role="img" aria-label="Luzi, una pantera negra de ojos color miel">'
  + '<defs><radialGradient id="halo'+uid+'" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#8b5cf6" stop-opacity=".55"/><stop offset=".65" stop-color="#5b34c9" stop-opacity=".22"/><stop offset="1" stop-color="#5b34c9" stop-opacity="0"/></radialGradient>'
  + '<radialGradient id="honey'+uid+'" cx="50%" cy="45%" r="60%"><stop offset="0" stop-color="#ffe3a0"/><stop offset=".55" stop-color="#f0b448"/><stop offset="1" stop-color="#c47f1c"/></radialGradient>'
  + '<linearGradient id="rim'+uid+'" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#b79cff"/><stop offset=".55" stop-color="#6d45e0"/><stop offset="1" stop-color="#d9d6e8"/></linearGradient>'
  + '<radialGradient id="fur'+uid+'" cx="50%" cy="35%" r="75%"><stop offset="0" stop-color="#1b1330"/><stop offset="1" stop-color="#07040f"/></radialGradient></defs>'
  + '<circle cx="200" cy="205" r="196" fill="url(#halo'+uid+')"/>'
  + '<circle cx="200" cy="205" r="178" fill="none" stroke="#d9d6e8" stroke-opacity=".3" stroke-width="1"/>'
  + '<circle class="ring" cx="200" cy="205" r="190" fill="none" style="stroke:var(--metal)" stroke-opacity=".6" stroke-width="1.4" stroke-dasharray="1 10" stroke-linecap="round"/>'
  + '<g class="earL"><path d="M96 156 C78 108 88 64 116 34 C146 56 172 84 186 112 Z" fill="url(#fur'+uid+')" stroke="url(#rim'+uid+')" stroke-width="2.5" stroke-linejoin="round"/><path d="M112 128 C106 98 112 76 122 60 C138 74 152 92 160 110 Z" fill="#2a1b4d"/></g>'
  + '<g class="earR"><path d="M304 156 C322 108 312 64 284 34 C254 56 228 84 214 112 Z" fill="url(#fur'+uid+')" stroke="url(#rim'+uid+')" stroke-width="2.5" stroke-linejoin="round"/><path d="M288 128 C294 98 288 76 278 60 C262 74 248 92 240 110 Z" fill="#2a1b4d"/></g>'
  + '<path d="M150 336 C182 360 218 360 250 336" fill="none" stroke="#6d45e0" stroke-width="7" stroke-linecap="round"/>'
  + '<path d="M200 346 C118 346 68 292 64 222 C60 168 94 128 138 112 C166 102 234 102 262 112 C306 128 340 168 336 222 C332 292 282 346 200 346 Z" fill="url(#fur'+uid+')" stroke="url(#rim'+uid+')" stroke-width="2.5"/>'
  + '<path d="M200 112 L200 142 M178 114 L184 138 M222 114 L216 138" fill="none" stroke="#35275c" stroke-width="3" stroke-linecap="round"/>'
  + '<path d="M82 232 C84 268 108 300 140 318" fill="none" stroke="#8b5cf6" stroke-opacity=".4" stroke-width="2" stroke-linecap="round"/><path d="M318 232 C316 268 292 300 260 318" fill="none" stroke="#8b5cf6" stroke-opacity=".4" stroke-width="2" stroke-linecap="round"/>'
  + '<ellipse class="glow" cx="148" cy="208" rx="48" ry="30" fill="#f0b448"/><ellipse class="glow" cx="252" cy="208" rx="48" ry="30" fill="#f0b448"/>'
  + '<g class="eye"><path d="M110 214 C124 188 160 184 186 206 C172 230 134 234 110 214 Z" fill="url(#honey'+uid+')" stroke="#07040f" stroke-width="2"/><g class="pupil"><ellipse cx="150" cy="209" rx="7" ry="17" fill="#07040f"/><circle cx="144" cy="201" r="3.2" fill="#fff6dc"/></g></g>'
  + '<g class="eye"><path d="M290 214 C276 188 240 184 214 206 C228 230 266 234 290 214 Z" fill="url(#honey'+uid+')" stroke="#07040f" stroke-width="2"/><g class="pupil"><ellipse cx="250" cy="209" rx="7" ry="17" fill="#07040f"/><circle cx="244" cy="201" r="3.2" fill="#fff6dc"/></g></g>'
  + '<ellipse cx="178" cy="292" rx="30" ry="22" fill="#110b20"/><ellipse cx="222" cy="292" rx="30" ry="22" fill="#110b20"/>'
  + '<path d="M182 258 C190 250 210 250 218 258 C216 270 207 278 200 281 C193 278 184 270 182 258 Z" fill="#3b2447" stroke="#6b4a86" stroke-width="1.5"/>'
  + '<path d="M192 257 C197 254 203 254 208 257" fill="none" stroke="#9c7bb8" stroke-width="2" stroke-linecap="round"/>'
  + '<ellipse class="mouthopen" cx="200" cy="291" rx="14" ry="12" fill="#2a1530"/>'
  + '<path d="M200 281 L200 294 M200 294 C190 308 174 306 166 298 M200 294 C210 308 226 306 234 298" fill="none" stroke="#7a68a8" stroke-width="2.2" stroke-linecap="round"/>'
  + '<path d="M170 284 C132 276 100 272 60 276 M170 292 C132 292 100 298 62 306 M172 276 C140 262 112 254 80 252" fill="none" stroke="#d9d6e8" stroke-opacity=".75" stroke-width="1.5" stroke-linecap="round"/>'
  + '<path d="M230 284 C268 276 300 272 340 276 M230 292 C268 292 300 298 338 306 M228 276 C260 262 288 254 320 252" fill="none" stroke="#d9d6e8" stroke-opacity=".75" stroke-width="1.5" stroke-linecap="round"/>'
  + '<circle cx="200" cy="360" r="8" style="fill:var(--metal);stroke:var(--dark)" stroke-width="1.5"/></svg>';
}
function setLuzi(state){
  uiState = state;
  var faces = document.querySelectorAll('svg.luzi');
  for(var i = 0; i < faces.length; i++) faces[i].setAttribute('class', 'luzi ' + state);
}

/* ---------- carga y pantallas ---------- */
function refresh(){
  return api('/api/state').then(function(d){
    S = d;
    document.body.setAttribute('data-metal', S.profile.metal);
    renderHero(); renderStories(); renderCards(); renderProgress(); renderSettings();
  });
}
function fmtDate(iso){
  try { return new Date(iso + 'T12:00:00').toLocaleDateString('es', {day:'numeric', month:'short'}); } catch(e){ return iso; }
}
function snip(t){ t = (t || 'clase').trim(); return t.length > 14 ? t.slice(0, 13) + '…' : t; }

function renderHero(){
  var cl = S.classes, last = cl.length ? cl[cl.length - 1] : null, active = S.session.active;
  $('#heroTitle').textContent = last ? 'Hoy seguimos donde lo dejamos.' : 'Hola, soy Luzi.';
  $('#heroText').textContent = 'Soy tu profe de inglés. Cuéntame en español qué viste en tu clase y lo practicamos juntos, paso a paso.';
  $('#heroCourse').textContent = 'Curso presencial: vas en la clase ' + S.profile.course_class + ' de ' + S.profile.course_total + '.';
  $('#heroSay').textContent = last ? ('La última clase vimos «' + last.topic + '». Quedamos en: ' + last.next_step) : 'Todavía no tenemos clases guardadas. Empecemos la primera: cuéntame qué viste hoy.';
  $('#btnStart').textContent = active ? 'Volver a la clase' : 'Empezar la clase de hoy';
  $('#btnReview').style.display = last ? '' : 'none';
}

function renderStories(){
  var box = $('#stories'); box.textContent = '';
  var list = S.classes.slice().reverse();
  if(!list.length){
    box.style.display = 'none';
    var p = $('#classPanel'); p.textContent = '';
    var e = el('div', 'empty', 'Aquí aparecerán tus clases. Termina tu primera clase con el botón «Terminar clase y guardar» y se guarda sola con su chat, sus palabras y dónde quedaron.');
    p.appendChild(e); return;
  }
  box.style.display = '';
  if(!selId || !list.some(function(c){ return c.id === selId; })) selId = list[0].id;
  list.forEach(function(c){
    var on = c.id === selId;
    var b = el('button', 'btn story'); b.type = 'button'; b.setAttribute('aria-pressed', on);
    b.setAttribute('aria-label', 'Clase ' + c.topic + ', ' + fmtDate(c.date));
    var ring = el('div', 'ring');
    ring.style.background = on ? 'var(--grad)' : 'linear-gradient(140deg,#8b5cf6,#d9d6e8 60%,#5b34c9)';
    ring.style.boxShadow = on ? '0 0 30px var(--glow)' : 'none';
    var inner = el('div', 'inner', snip(c.topic)); inner.style.color = on ? 'var(--soft)' : '#cfc8ea';
    ring.appendChild(inner); b.appendChild(ring);
    var lab = el('div', 'lab', c.topic); lab.style.color = on ? 'var(--soft)' : '#cfc8ea';
    b.appendChild(lab); b.appendChild(el('div', 'dt', fmtDate(c.date)));
    b.addEventListener('click', function(){ selId = c.id; expanded = false; renderStories(); });
    box.appendChild(b);
  });
  var rnd = el('button', 'btn story'); rnd.type = 'button'; rnd.setAttribute('aria-label', 'Abrir una clase al azar');
  var rr = el('div', 'ring'); rr.style.border = '2px dashed rgba(217,214,232,.5)'; rr.style.padding = '0'; rr.style.alignItems = 'center'; rr.style.justifyContent = 'center'; rr.style.color = 'var(--soft)';
  rr.innerHTML = '<svg viewBox="0 0 24 24" width="40" height="40" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="4"/><circle cx="9" cy="9" r="1.2" fill="currentColor"/><circle cx="15" cy="9" r="1.2" fill="currentColor"/><circle cx="9" cy="15" r="1.2" fill="currentColor"/><circle cx="15" cy="15" r="1.2" fill="currentColor"/></svg>';
  rnd.appendChild(rr); var rl = el('div', 'lab', 'Al azar'); rl.style.color = 'var(--soft)'; rnd.appendChild(rl);
  rnd.addEventListener('click', function(){
    var others = list.filter(function(c){ return c.id !== selId; });
    var pool = others.length ? others : list;
    selId = pool[Math.floor(Math.random() * pool.length)].id; expanded = false; renderStories();
  });
  box.appendChild(rnd);
  loadDetail();
}

function loadDetail(){
  var id = selId;
  api('/api/class/' + encodeURIComponent(id)).then(function(d){
    if(id !== selId) return;
    detail = d; renderPanel();
  }).catch(function(){ detail = null; renderPanel(); });
}

function renderText(box, text){
  text.split('\n').map(function(l){ return l.replace(/[*_`#]/g, '').replace(/^>\s*/, '').trim(); }).filter(function(l){ return l && !/^[>\-\s]*$/.test(l); }).forEach(function(l){
    var d = document.createElement('div');
    if(/^EN:/i.test(l)){ d.className = 'en'; d.textContent = stripQ(l.replace(/^EN:\s*/i, '')); }
    else if(/^(MEJOR|BETTER):/i.test(l)){ d.className = 'fix'; d.textContent = 'Mejor así: ' + stripQ(l.replace(/^(MEJOR|BETTER):\s*/i, '')); }
    else d.textContent = l;
    box.appendChild(d);
  });
}
function stripQ(s){ return s.replace(/^["“]+/, '').replace(/["”]+$/, '').trim(); }
function bubble(role, text){
  var b = el('div', 'bubble ' + (role === 'user' ? 'you' : 'luz'));
  b.appendChild(el('div', 'who', role === 'user' ? 'Tú' : 'Luzi'));
  renderText(b, text); return b;
}

function renderPanel(){
  var p = $('#classPanel'); p.textContent = '';
  var c = S.classes.filter(function(x){ return x.id === selId; })[0]; if(!c) return;
  var panel = el('div', 'panel'); panel.setAttribute('aria-live', 'polite');
  var left = el('div', 'col');
  var dt = el('div', 'muted', fmtDate(c.date)); dt.style.fontSize = '15px'; left.appendChild(dt);
  var h = el('h3', null, c.topic); h.style.fontSize = '46px'; h.style.margin = '2px 0 14px'; left.appendChild(h);
  var sm = el('p', null, c.summary); sm.style.margin = '0 0 14px'; sm.style.color = 'var(--text)'; left.appendChild(sm);
  var nx = el('p'); nx.style.margin = '0 0 20px'; nx.style.color = 'var(--text)';
  var nb = el('b', null, 'Quedaron en: '); nb.style.color = 'var(--soft)'; nx.appendChild(nb); nx.appendChild(document.createTextNode(c.next_step)); left.appendChild(nx);
  var ws = el('div'); ws.style.marginBottom = '28px';
  (c.new_words || []).forEach(function(w){ ws.appendChild(el('span', 'chip', w.en + ' = ' + w.es)); });
  left.appendChild(ws);
  var row = el('div'); row.style.cssText = 'display:flex;flex-wrap:wrap;gap:12px';
  var b1 = el('button', 'btn pill gold', 'Retomar esta clase'); b1.type = 'button';
  var b2 = el('button', 'btn pill violet', 'Hacer quiz'); b2.type = 'button';
  var b3 = el('button', 'btn pill', expanded ? 'Ver menos' : 'Ver chat completo'); b3.type = 'button';
  b1.addEventListener('click', function(){ startMode('resume', c.id); });
  b2.addEventListener('click', function(){ startMode('quiz', c.id); });
  b3.addEventListener('click', function(){ expanded = !expanded; renderPanel(); });
  row.appendChild(b1); row.appendChild(b2); row.appendChild(b3); left.appendChild(row);
  var right = el('div', 'col msgs');
  var msgs = detail && detail.messages ? detail.messages : [];
  if(!msgs.length){ var n = el('div', 'muted', 'El chat de esta clase no se guardó.'); right.appendChild(n); }
  (expanded ? msgs : msgs.slice(-4)).forEach(function(m){ right.appendChild(bubble(m.role, m.content)); });
  panel.appendChild(left); panel.appendChild(right); p.appendChild(panel);
}

/* ---------- tarjetas ---------- */
function renderCards(){
  cards = S.words_due.slice(); cardTotal = cards.length; cardDone = 0; flipped = false; cardMsg = ''; drawCard();
}
function drawCard(){
  var a = $('#cardArea'); a.textContent = '';
  if(!cards.length){
    var msg = S.words_total ? 'No tienes tarjetas para hoy. ¡Vuelve mañana!' : 'Tus tarjetas aparecen cuando termines tu primera clase. Luzi guarda ahí las palabras nuevas.';
    a.appendChild(el('div', 'empty', cardMsg ? cardMsg + ' ' + msg : msg)); return;
  }
  var c = cards[0];
  var cnt = el('div', 'muted', 'Tarjeta ' + (cardDone + 1) + ' de ' + cardTotal); cnt.style.cssText = 'margin-bottom:10px;font-size:15px'; a.appendChild(cnt);
  var f = el('button', 'btn flip'); f.type = 'button'; f.setAttribute('aria-label', 'Voltear la tarjeta');
  if(!flipped){
    var w = el('div', 'serif', c.en); w.style.cssText = 'font-weight:600;font-size:64px;line-height:1;color:var(--soft)'; f.appendChild(w);
    var h = el('div', 'muted', 'Toca para ver qué significa'); h.style.fontSize = '15px'; f.appendChild(h);
  } else {
    var es = el('div', null, c.es); es.style.cssText = 'font-size:26px;font-weight:700'; f.appendChild(es);
    if(c.ex){ var ex = el('div', 'serif', c.ex); ex.style.cssText = 'font-weight:500;font-size:28px;line-height:1.2;color:var(--soft)'; f.appendChild(ex); }
  }
  f.addEventListener('click', function(){ flipped = !flipped; drawCard(); });
  a.appendChild(f);
  var row = el('div'); row.style.cssText = 'display:flex;gap:12px;margin:18px 0 12px';
  var again = el('button', 'btn pill', 'Otra vez'); again.type = 'button'; again.style.flex = '1';
  var know = el('button', 'btn pill gold', 'La sé'); know.type = 'button'; know.style.flex = '1';
  again.addEventListener('click', function(){ answerCard(c, false); });
  know.addEventListener('click', function(){ answerCard(c, true); });
  row.appendChild(again); row.appendChild(know); a.appendChild(row);
  var m = el('div', null, cardMsg || 'Toca la tarjeta para ver la respuesta.'); m.style.cssText = 'min-height:26px;font-size:15px;color:var(--text)'; m.setAttribute('aria-live', 'polite'); a.appendChild(m);
}
function answerCard(c, known){
  api('/api/cards/answer', {en: c.en, known: known}).then(function(d){
    cards.shift(); cardDone++; flipped = false;
    cardMsg = known ? ('Bien. Esta vuelve en ' + d.days + (d.days === 1 ? ' día.' : ' días.')) : 'Anotada. Esta vuelve mañana.';
    drawCard();
  }).catch(function(e){ toast(e.message); });
}

/* ---------- progreso y ajustes ---------- */
function renderProgress(){
  var cc = S.profile.course_class, tot = S.profile.course_total;
  $('#courseText').textContent = 'Curso presencial: clase ' + cc + ' de ' + tot + '. Faltan ' + (tot - cc) + '.';
  var t = $('#ticks'); t.textContent = ''; t.setAttribute('aria-label', cc + ' de ' + tot + ' clases completadas');
  for(var i = 0; i < tot; i++){ var x = document.createElement('i'); x.style.background = i < cc ? 'var(--metal)' : 'rgba(217,214,232,.18)'; t.appendChild(x); }
  var pr = S.progress;
  $('#streakTitle').textContent = pr.streak ? ('Racha de ' + pr.streak + (pr.streak === 1 ? ' día' : ' días')) : 'Sin racha todavía';
  var d = $('#days'); d.textContent = ''; d.setAttribute('aria-label', pr.streak + ' días seguidos con clase');
  pr.days.forEach(function(on){ var x = document.createElement('i'); x.style.background = on ? 'linear-gradient(140deg,#8b5cf6,#b79cff)' : 'rgba(217,214,232,.15)'; d.appendChild(x); });
  var e = $('#errors'); e.textContent = '';
  if(!pr.errors.length){ e.appendChild(el('div', 'muted', 'Todavía no hay errores anotados. Aparecen cuando termines una clase.')); }
  var max = pr.errors.length ? pr.errors[0].count : 1;
  pr.errors.forEach(function(it){
    var w = el('div'); var h = el('div'); h.style.cssText = 'display:flex;justify-content:space-between;gap:12px;margin-bottom:6px';
    h.appendChild(el('span', null, it.name)); var c = el('span', 'muted', it.count + (it.count === 1 ? ' vez' : ' veces')); h.appendChild(c);
    var bar = el('div', 'errbar'); var b = document.createElement('b'); b.style.width = Math.round(it.count / max * 100) + '%'; bar.appendChild(b);
    w.appendChild(h); w.appendChild(bar); e.appendChild(w);
  });
  var mt = $('#moodTitle'), mx = $('#moodText');
  if(pr.streak >= 3){ mt.textContent = 'Hoy Luzi está orgullosa'; mx.textContent = 'Llevas ' + pr.streak + ' días seguidos. Sigue así.'; }
  else if(pr.errors.length){ mt.textContent = 'Hoy Luzi está curiosa'; mx.textContent = 'Te trabaste con «' + pr.errors[0].name + '», así que empezará por ahí.'; }
  else { mt.textContent = 'Hoy Luzi está tranquila'; mx.textContent = 'Ronronea cuando aciertas, se pone curiosa cuando te trabas y se pone orgullosa cuando mantienes la racha.'; }
}

var saveTimer = null;
function saveSettings(){
  clearTimeout(saveTimer);
  saveTimer = setTimeout(function(){
    api('/api/settings', S.profile).then(function(p){ S.profile = p; renderHero(); renderProgress(); }).catch(function(e){ toast(e.message); });
  }, 400);
}
function renderSettings(){
  var p = S.profile;
  $('#level').value = p.level; $('#course').value = p.course_class; $('#speed').value = p.speed; $('#metal').value = p.metal;
  $('#speedLabel').textContent = 'Velocidad del inglés: ' + Number(p.speed).toFixed(2) + 'x';
  $('#pause').value = p.pause; $('#pauseLabel').textContent = 'Paciencia al hablar: ' + Number(p.pause).toFixed(1) + ' s';
  fillVoices(); fillModels();
  $('#autoStart').checked = p.auto_start; $('#reviewFirst').checked = p.review_first; $('#voice').checked = p.voice;
}
function bindSettings(){
  $('#level').addEventListener('change', function(e){ S.profile.level = e.target.value; saveSettings(); });
  $('#course').addEventListener('change', function(e){ var v = parseInt(e.target.value, 10); if(v >= 1 && v <= 60){ S.profile.course_class = v; saveSettings(); renderProgress(); renderHero(); } });
  $('#speed').addEventListener('input', function(e){ S.profile.speed = parseFloat(e.target.value); $('#speedLabel').textContent = 'Velocidad del inglés: ' + S.profile.speed.toFixed(2) + 'x'; saveSettings(); });
  $('#pause').addEventListener('input', function(e){ S.profile.pause = parseFloat(e.target.value); $('#pauseLabel').textContent = 'Paciencia al hablar: ' + S.profile.pause.toFixed(1) + ' s'; saveSettings(); });
  $('#model').addEventListener('change', function(e){ S.profile.model = e.target.value; saveSettings(); toast('Cambié el cerebro a ' + e.target.value + '. La primera respuesta tarda un poco más mientras carga.'); });
  $('#vEs').addEventListener('change', function(e){ S.profile.voice_es = e.target.value; saveSettings(); });
  $('#vEn').addEventListener('change', function(e){ S.profile.voice_en = e.target.value; saveSettings(); });
  $('#btnVoiceTest').addEventListener('click', function(){
    speechSynthesis.cancel();
    utter('Hola, soy Luzi. Así sueno cuando te hablo en español.', 'es'); utter('Hello, I am Luzi. This is how I sound in English.', 'en');
  });
  $('#metal').addEventListener('change', function(e){ S.profile.metal = e.target.value; document.body.setAttribute('data-metal', e.target.value); saveSettings(); });
  $('#autoStart').addEventListener('change', function(e){ S.profile.auto_start = e.target.checked; saveSettings(); });
  $('#reviewFirst').addEventListener('change', function(e){ S.profile.review_first = e.target.checked; saveSettings(); });
  $('#voice').addEventListener('change', function(e){ S.profile.voice = e.target.checked; if(!e.target.checked) speechSynthesis.cancel(); saveSettings(); });
  $('#btnBackup').addEventListener('click', function(){
    api('/api/backup', {}).then(function(d){ $('#memMsg').textContent = 'Copia guardada en la carpeta «' + d.folder + '».'; }).catch(function(e){ $('#memMsg').textContent = e.message; });
  });
  $('#btnFolder').addEventListener('click', function(){
    api('/api/open-folder', {}).then(function(d){ $('#memMsg').textContent = d.ok ? 'Abrí la carpeta de memoria.' : 'No pude abrirla. Está en profe_ingles, dentro de «memoria».'; }).catch(function(e){ $('#memMsg').textContent = e.message; });
  });
}

/* ---------- voz de salida ---------- */
var ES_WORDS = /\b(el|la|los|las|un|una|de|que|es|en|y|para|con|por|tu|te|se|lo|como|esto|esta|muy|hoy|vamos|ahora|dime|bien|vez|puedes|quieres|ejemplo|palabra)\b/i;
function langOf(l){ return (/[áéíóúñ¿¡«»]/i.test(l) || ES_WORDS.test(l)) ? 'es' : 'en'; }
function toSegments(text){
  return text.split('\n').map(function(l){ return l.replace(/[*_`#]/g, '').replace(/^>\s*/, '').trim(); }).filter(function(l){ return l && !/^[>\-\s]*$/.test(l); }).map(function(l){
    if(/^EN:/i.test(l)) return {lang:'en', text: stripQ(l.replace(/^EN:\s*/i, ''))};
    if(/^(MEJOR|BETTER):/i.test(l)) return {lang:'en', text: stripQ(l.replace(/^(MEJOR|BETTER):\s*/i, ''))};
    return {lang: langOf(l), text: l.replace(/[«»]/g, '"')};
  }).filter(function(s){ return s.text; });
}
function voiceScore(v){ return /natural/i.test(v.name) ? 3 : /online/i.test(v.name) ? 2 : /google/i.test(v.name) ? 1 : 0; }
function voicesFor(lang){
  return speechSynthesis.getVoices().filter(function(v){ return v.lang.toLowerCase().indexOf(lang) === 0; }).sort(function(a, b){ return voiceScore(b) - voiceScore(a); });
}
function pickVoice(lang){
  var all = voicesFor(lang), want = S && S.profile['voice_' + lang];
  if(want){ var f = all.filter(function(v){ return v.name === want; })[0]; if(f) return f; }
  return all[0] || null;
}
function fillModels(){
  var sel = $('#model'); sel.textContent = '';
  var list = (S.models || []).slice();
  if(S.profile.model && list.indexOf(S.profile.model) < 0 && list.indexOf(S.profile.model + ':latest') >= 0) S.profile.model = S.profile.model + ':latest';
  if(S.profile.model && list.indexOf(S.profile.model) < 0) list.unshift(S.profile.model);
  list.forEach(function(m){ var o = document.createElement('option'); o.value = m; o.textContent = m + (S.models.indexOf(m) < 0 ? '  (no instalado)' : ''); sel.appendChild(o); });
  sel.value = S.profile.model || '';
  $('#modelHelp').textContent = S.models.length ? 'Solo aparecen los que tienes descargados. Para otro: «ollama pull nombre» en PowerShell y recarga la página.' : 'No pude ver tus modelos. ¿Está abierto Ollama?';
}
function fillVoices(){
  if(!S) return;
  [['es', '#vEs'], ['en', '#vEn']].forEach(function(p){
    var sel = $(p[1]); sel.textContent = '';
    var auto = document.createElement('option'); auto.value = ''; auto.textContent = 'Automática (la más natural)'; sel.appendChild(auto);
    voicesFor(p[0]).forEach(function(v){ var o = document.createElement('option'); o.value = v.name; o.textContent = v.name + (voiceScore(v) >= 2 ? '  (natural)' : ''); sel.appendChild(o); });
    sel.value = S.profile['voice_' + p[0]] || '';
    if(sel.value !== (S.profile['voice_' + p[0]] || '')) sel.value = '';
  });
}
if('speechSynthesis' in window) speechSynthesis.onvoiceschanged = fillVoices;
function utter(text, lang, onstart, onend){
  var u = new SpeechSynthesisUtterance(text), v = pickVoice(lang);
  if(v) u.voice = v;
  u.lang = lang === 'es' ? 'es-CO' : 'en-US';
  u.rate = lang === 'en' ? S.profile.speed : 1.0;
  if(onstart) u.onstart = onstart;
  if(onend){ u.onend = onend; u.onerror = onend; }
  speechSynthesis.speak(u); return u;
}
function speak(text){
  speechSynthesis.cancel();
  if(!S.profile.voice){ setLuzi('idle'); return; }
  var segs = toSegments(text);
  if(!segs.length){ setLuzi('idle'); return; }
  var done = function(){ setLuzi('idle'); status(''); };
  segs.forEach(function(seg, i){
    utter(seg.text, seg.lang,
      i === 0 ? function(){ setLuzi('speaking'); status('Hablando... (toca un micrófono para pararla)'); } : null,
      i === segs.length - 1 ? done : null);
  });
}
function status(t){ $('#ovStatus').textContent = t; }

/* ---------- clase (chat) ---------- */
function drawMessages(){
  var box = $('#ovMsgs'); box.textContent = '';
  (S.session.messages || []).forEach(function(m){ box.appendChild(bubble(m.role, m.content)); });
  box.scrollTop = box.scrollHeight;
}
function openChat(){
  $('#ovTitle').textContent = S.session.title;
  $('#chatView').hidden = false; document.body.style.overflow = 'hidden';
  drawMessages(); status(''); setLuzi('idle');
}
function closeChat(){
  speechSynthesis.cancel(); if(rec && uiState === 'listening'){ discard = true; try{ rec.abort(); }catch(e){} }
  $('#chatView').hidden = true; document.body.style.overflow = ''; setLuzi('idle'); refresh();
}
function setBusy(b){ busy = b; var bs = document.querySelectorAll('.btn'); for(var i = 0; i < bs.length; i++){ if(bs[i].id === 'btnEnd' || bs[i].id === 'btnMin' || bs[i].classList.contains('mic')) bs[i].disabled = b && bs[i].id === 'btnEnd'; } }

function startMode(mode, classId){
  if(busy) return;
  if(mode === 'today' && S.session.active && S.session.mode === 'today'){ openChat(); return; }
  busy = true; toast('Preparando la clase...');
  api('/api/start', {mode: mode, class_id: classId || null}).then(function(d){
    busy = false; $('#toast').hidden = true;
    S.session = d.session;
    if(d.saved) toast('Guardé tu clase anterior: «' + d.saved.topic + '».');
    openChat();
    var last = S.session.messages[S.session.messages.length - 1];
    if(last) speak(last.content);
    refresh();
  }).catch(function(e){ busy = false; toast(e.message); });
}

function setBubbleText(b, text){
  while(b.childNodes.length > 1) b.removeChild(b.lastChild);
  renderText(b, text);
}
function send(text){
  text = (text || '').trim(); if(!text || busy) return;
  speechSynthesis.cancel();
  S.session.messages.push({role:'user', content: text});
  var box = $('#ovMsgs'); box.appendChild(bubble('user', text)); box.scrollTop = box.scrollHeight;
  busy = true; setLuzi('thinking'); status('Pensando...');
  var full = '', pending = '', bub = null, queued = 0, ended = 0, finished = false, gotAny = false;
  function finishSpeech(){ if(finished && ended >= queued){ setLuzi('idle'); status(''); } }
  function speakLine(line){
    if(!S.profile.voice) return;
    toSegments(line).forEach(function(seg){
      queued++;
      utter(seg.text, seg.lang,
        function(){ setLuzi('speaking'); status('Hablando... (toca un micrófono para pararla)'); },
        function(){ ended++; finishSpeech(); });
    });
  }
  function onDelta(piece){
    if(!gotAny){ gotAny = true; bub = bubble('assistant', ''); box.appendChild(bub); status(''); if(!S.profile.voice) setLuzi('thinking'); }
    full += piece; pending += piece;
    setBubbleText(bub, full); box.scrollTop = box.scrollHeight;
    var idx;
    while((idx = pending.indexOf('\n')) >= 0){ var line = pending.slice(0, idx); pending = pending.slice(idx + 1); speakLine(line); }
  }
  function fail(msg){
    busy = false;
    if(!gotAny){ S.session.messages.pop(); drawMessages(); }
    setLuzi('idle'); status('');
    toast('No pude responder: ' + msg + ' ¿Está abierto Ollama?');
  }
  fetch('/api/chat', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({text: text})}).then(function(r){
    if(!r.ok) return r.json().then(function(d){ throw new Error(d.error || 'Error'); });
    var reader = r.body.getReader(), dec = new TextDecoder(), buf = '';
    function handle(line){
      if(!line.trim()) return;
      var m = JSON.parse(line);
      if(m.delta) onDelta(m.delta);
      else if(m.error) throw new Error(m.error);
      else if(m.done){
        if(pending.trim()){ speakLine(pending); pending = ''; }
        busy = false; finished = true;
        S.session.messages.push({role:'assistant', content: full.trim()});
        if(!queued){ setLuzi('idle'); status(''); } else finishSpeech();
      }
    }
    function pump(){
      return reader.read().then(function(res){
        if(res.done){ if(buf) handle(buf); if(busy) throw new Error('Se cortó la respuesta.'); return; }
        buf += dec.decode(res.value, {stream:true});
        var lines = buf.split('\n'); buf = lines.pop();
        lines.forEach(handle);
        return pump();
      });
    }
    return pump();
  }).catch(function(e){ fail(e.message); });
}

function finishClass(){
  if(busy) return;
  speechSynthesis.cancel(); busy = true; setLuzi('thinking'); status('Guardando la clase... (puede tardar unos segundos)');
  $('#btnEnd').disabled = true;
  api('/api/end', {}).then(function(d){
    busy = false; $('#btnEnd').disabled = false; setLuzi('idle'); status('');
    if(d.status === 'short'){ toast('Todavía no hay nada que guardar. Habla un poco más con Luzi.'); return; }
    if(d.status === 'error'){ toast('No pude guardar la clase. Revisa que Ollama esté abierto e intenta de nuevo.'); return; }
    if(d.status === 'none'){ closeChat(); return; }
    var s = d.summary, box = $('#ovMsgs'); box.textContent = '';
    var card = el('div', 'card-sum');
    [['Clase guardada', s.topic], ['Resumen', s.summary], ['Palabras nuevas', (s.new_words || []).map(function(w){ return w.en + ' = ' + w.es; }).join(', ') || 'ninguna'], ['Para repasar', (s.mistakes || []).join('; ') || 'nada especial'], ['Tarea', s.homework], ['La próxima vez', s.next_step]].forEach(function(p){
      var line = el('div'); var b = el('b', null, p[0] + ': '); line.appendChild(b); line.appendChild(document.createTextNode(p[1])); card.appendChild(line);
    });
    box.appendChild(card);
    var close = el('button', 'btn pill gold', 'Cerrar'); close.type = 'button'; close.style.margin = '8px 0';
    close.addEventListener('click', closeChat); box.appendChild(close);
    S.session = {active: false};
    $('#btnEnd').style.display = 'none';
    $('#ovTitle').textContent = 'Clase guardada';
  }).catch(function(e){ busy = false; $('#btnEnd').disabled = false; setLuzi('idle'); status(''); toast(e.message); });
}

/* ---------- micrófono ---------- */
var heard = '', silenceTimer = null, discard = false;
function setupMic(){
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if(!SR) return;
  rec = new SR(); rec.interimResults = true; rec.continuous = true; rec.maxAlternatives = 1;
  rec.onstart = function(){ heard = ''; setLuzi('listening'); status('Escuchando... habla con calma. Toca el micrófono otra vez cuando termines.'); };
  rec.onresult = function(ev){
    var t = '';
    for(var i = 0; i < ev.results.length; i++) t += ev.results[i][0].transcript + ' ';
    heard = t.replace(/\s+/g, ' ').trim();
    $('#ovLive').textContent = heard;
    clearTimeout(silenceTimer);
    silenceTimer = setTimeout(function(){ try{ rec.stop(); }catch(e){} }, S.profile.pause * 1000);
  };
  rec.onerror = function(ev){
    if(ev.error === 'not-allowed' || ev.error === 'service-not-allowed') toast('No puedo usar el micrófono. Permítelo en el navegador (candado junto a la dirección) y en la privacidad de Windows.');
    else if(ev.error === 'no-speech') status('No te escuché. Intenta de nuevo.');
    else if(ev.error === 'network') toast('El reconocimiento de voz necesita internet.');
  };
  rec.onend = function(){
    clearTimeout(silenceTimer);
    $('#ovLive').textContent = ''; $('#micEs').classList.remove('on'); $('#micEn').classList.remove('on');
    var t = heard; heard = '';
    if(uiState === 'listening') setLuzi('idle');
    if(discard){ discard = false; return; }
    if(t){ status(''); send(t); }
  };
}
function listen(lang, btn){
  if(uiState === 'speaking'){ speechSynthesis.cancel(); setLuzi('idle'); status(''); return; }
  if(uiState === 'listening'){ rec.stop(); return; }
  if(busy) return;
  if(!rec){ toast('Abre esta página en Chrome o Edge: este navegador no tiene reconocimiento de voz.'); return; }
  rec.lang = lang; btn.classList.add('on');
  try{ rec.start(); }catch(e){}
}

/* ---------- arranque ---------- */
function init(){
  $('#heroFace').innerHTML = panther('h');
  $('#chatFace').innerHTML = panther('c');
  bindSettings();
  setupMic();
  $('#btnStart').addEventListener('click', function(){ startMode('today'); });
  $('#btnReview').addEventListener('click', function(){
    var last = S.classes[S.classes.length - 1]; if(last) startMode('quiz', last.id);
  });
  var modeBtns = document.querySelectorAll('[data-mode]');
  for(var i = 0; i < modeBtns.length; i++) (function(b){ b.addEventListener('click', function(){ startMode(b.getAttribute('data-mode')); }); })(modeBtns[i]);
  $('#btnMin').addEventListener('click', closeChat);
  $('#btnEnd').addEventListener('click', finishClass);
  $('#micEs').addEventListener('click', function(e){ listen('es-CO', e.currentTarget); });
  $('#micEn').addEventListener('click', function(e){ listen('en-US', e.currentTarget); });
  $('#form').addEventListener('submit', function(ev){ ev.preventDefault(); var t = $('#txt').value; $('#txt').value = ''; send(t); });
  document.addEventListener('keydown', function(ev){ if(ev.key === 'Escape' && !$('#chatView').hidden) closeChat(); });
  refresh().then(function(){
    if(S.profile.auto_start && !S.session.active && !autoDone){ autoDone = true; startMode('today'); }
  }).catch(function(){ toast('No pude conectar con el servidor de Luzi.'); });
}
init();
})();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------- servidor

class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _line(self, obj):
        self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        self.wfile.flush()

    def _stream_chat(self, text):
        if not session:
            self._json(400, {"error": "No hay una clase abierta."})
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            for piece in chat_stream(text):
                self._line({"delta": piece})
            self._line({"done": True})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self._line({"error": str(e)})
            except Exception:
                pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/state":
            with LOCK:
                self._json(200, full_state())
        elif path.startswith("/api/class/"):
            cid = path[len("/api/class/"):]
            if not SAFE_ID.match(cid):
                self._json(400, {"error": "id no válido"})
                return
            classes = load_classes()
            c = find_class(classes, cid)
            if not c:
                self._json(404, {"error": "No encontré esa clase."})
                return
            messages = load_json(CHATS_DIR / f"{cid}.json", [])
            self._json(200, {"meta": c, "messages": messages if isinstance(messages, list) else []})
        else:
            self._send(200, PAGE, "text/html")

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(payload, dict):
                payload = {}
        except Exception:
            self._json(400, {"error": "petición no válida"})
            return
        path = self.path.split("?")[0]
        try:
            with LOCK:
                if path == "/api/start":
                    saved = start_session(str(payload.get("mode", "today")), payload.get("class_id"))
                    self._json(200, {"session": session_view(), "saved": saved})
                elif path == "/api/chat":
                    text = str(payload.get("text", "")).strip()
                    if not text:
                        self._json(400, {"error": "mensaje vacío"})
                        return
                    self._stream_chat(text)
                elif path == "/api/end":
                    status, summary = finish_class()
                    self._json(200, {"status": status, "summary": summary})
                elif path == "/api/cards/answer":
                    days = answer_card(str(payload.get("en", "")), bool(payload.get("known")))
                    if days is None:
                        self._json(404, {"error": "No encontré esa tarjeta."})
                    else:
                        self._json(200, {"days": days})
                elif path == "/api/settings":
                    self._json(200, update_settings(payload))
                elif path == "/api/backup":
                    self._json(200, {"folder": backup_memory()})
                elif path == "/api/open-folder":
                    self._json(200, {"ok": open_memory_folder()})
                else:
                    self._json(404, {"error": "no encontrado"})
        except ValueError as e:
            self._json(400, {"error": str(e)})
        except Exception as e:
            self._json(500, {"error": str(e)})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    MEM_DIR.mkdir(exist_ok=True)
    CHATS_DIR.mkdir(exist_ok=True)
    if not PROFILE_FILE.exists():
        save_json(PROFILE_FILE, default_profile())
    restore_session()
    threading.Thread(target=warm_up, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://localhost:{PORT}"
    print(f"Luzi esta lista en {url}  (Ctrl+C para detenerla)")
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Hasta luego!")