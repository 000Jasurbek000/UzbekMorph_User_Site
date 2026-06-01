"""
web/views.py — UzbekMorph Django views
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime
import io
import json
import re
import tempfile
import threading
import uuid
from pathlib import Path

from django.conf import settings
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from web import db_service

# ── Admin credentials (settings or env) ────────────────────────────────────
ADMIN_USERNAME = settings.ADMIN_USERNAME
ADMIN_PASSWORD = settings.ADMIN_PASSWORD


def _is_admin(request) -> bool:
    return request.session.get("is_admin") is True


def admin_login_view(request):
    """Login sahifasi — GET: forma ko'rsat, POST: tekshir."""
    raw_next = request.GET.get("next") or request.POST.get("next") or ""
    next_url = raw_next if (raw_next and raw_next not in ("/admin/", "/admin-login/", "/admin/home/")) else "/admin/dashboard/"

    if _is_admin(request):
        return redirect("/admin/dashboard/")

    error = None
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "").strip()
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            request.session["is_admin"] = True
            request.session.save()
            return redirect(next_url)
        error = "Login yoki parol noto'g'ri. Qayta urinib ko'ring."
    return render(request, "web/admin_login.html", {"error": error, "next": next_url})


def admin_logout_view(request):
    request.session.flush()
    return redirect("/")

from web.ml.tensor_fsm import TensorFSM, refine_suffix_segments
from web.preprocess import (
    CASE_SUFFIXES,
    DERIVATIONAL_SUFFIXES,
    NUMERAL_SUFFIXES,
    PL_SUFFIXES,
    POSS_SUFFIXES,
    PREFIXES,
    SAFE_DERIVATIONAL_SUFFIXES,
    normalize_text,
    split_pipe,
)

# ── Global model singleton ──────────────────────────────────────────────────
_model: TensorFSM | None = None
_model_lock = threading.Lock()

# Faol model va dataset yo'llari (barcha sahifalarda aks etadi)
_active_model_path: str = ""
_active_data_path: str = ""
_upload_sessions: dict[str, dict] = {}
_generated_exports: dict[str, Path] = {}


def _save_runtime_state() -> None:
    try:
        db_service.save_runtime_paths(_active_model_path, _active_data_path)
    except Exception:
        state_path = Path(settings.BASE_DIR) / "data" / "runtime_state.json"
        state_path.parent.mkdir(exist_ok=True)
        state_path.write_text(
            json.dumps(
                {"active_model_path": _active_model_path, "active_data_path": _active_data_path},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )


def _load_runtime_state() -> dict:
    try:
        return db_service.load_runtime_paths()
    except Exception:
        state_path = Path(settings.BASE_DIR) / "data" / "runtime_state.json"
        if state_path.exists():
            try:
                return json.loads(state_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}


def _set_active_data_path(path: str) -> None:
    global _active_data_path
    _active_data_path = str(path)
    _save_runtime_state()
    _invalidate_metrics_cache()


def _get_model() -> TensorFSM | None:
    return _model


def _invalidate_metrics_cache() -> None:
    """Model yoki dataset o'zgarganda statistika keshini tozalaydi."""
    global _dashboard_stats_cache, _dashboard_stats_model_path, _evaluate_cache, _evaluate_cache_key
    _dashboard_stats_cache = {}
    _dashboard_stats_model_path = ""
    _evaluate_cache = {}
    _evaluate_cache_key = ""


def _load_model_from_path(path: str) -> TensorFSM:
    global _model, _active_model_path
    m = TensorFSM.load(path)
    with _model_lock:
        _model = m
        _active_model_path = str(path)
        _save_runtime_state()
    _invalidate_metrics_cache()
    return m


def _try_load_default() -> None:
    global _model, _active_model_path, _active_data_path
    state = _load_runtime_state()
    model_path = state.get("active_model_path") or settings.DEFAULT_MODEL_PATH
    data_path = state.get("active_data_path") or settings.DEFAULT_DATA_PATH
    if Path(model_path).exists() and _model is None:
        try:
            _load_model_from_path(model_path)
            _active_data_path = str(data_path)
            _save_runtime_state()
        except Exception:
            pass


# Auto-load on startup
_try_load_default()


# ── Helper functions ────────────────────────────────────────────────────────
def _segment_kind(index: int, segment: str) -> str:
    if index == 0 and segment in PREFIXES:
        return "prefix"
    if index == 0:
        return "stem"
    if segment in DERIVATIONAL_SUFFIXES:
        return "derivational"
    if segment in PL_SUFFIXES:
        return "plural"
    if segment in POSS_SUFFIXES:
        return "possessive"
    if segment in CASE_SUFFIXES:
        return "case"
    return "other"


KIND_LABELS = {
    "prefix": "Prefiks",
    "stem": "O'zak",
    "derivational": "So'z yasovchi",
    "plural": "Ko'plik",
    "possessive": "Egalik",
    "case": "Kelishik",
    "other": "Qo'shimcha",
}

KIND_COLORS = {
    "prefix":      "#6366f1",
    "stem":        "#10b981",
    "derivational":"#f59e0b",
    "plural":      "#3b82f6",
    "possessive":  "#8b5cf6",
    "case":        "#ef4444",
    "other":       "#6b7280",
}


def _build_segment_info(segments: list[str]) -> list[dict]:
    result = []
    for i, seg in enumerate(segments):
        kind = _segment_kind(i, seg)
        result.append({
            "text": seg,
            "kind": kind,
            "label": KIND_LABELS[kind],
            "color": KIND_COLORS[kind],
        })
    return result


def _simple_lexicon_segment(word: str) -> list[str]:
    normalized = word.strip().lower()
    if not normalized:
        return []
    return refine_suffix_segments([normalized])


# ── Activity logging ────────────────────────────────────────────────────────
def _log_request(action: str = "analyze") -> None:
    """Har bir API chaqiruvni SQLite bazaga yozadi."""
    try:
        db_service.log_activity(action)
    except Exception:
        pass


# ── Views ───────────────────────────────────────────────────────────────────
def _base_ctx(request) -> dict:
    return {
        "model_loaded": _get_model() is not None,
        "model_path": _active_model_path or settings.DEFAULT_MODEL_PATH,
        "data_path": _active_data_path or settings.DEFAULT_DATA_PATH,
        "public_stats": _get_public_metrics(),
    }



EXAMPLE_WORDS = [
    "kitoblarimdan", "tashkilotlarning", "shartnomasi",
    "farg'onada", "prezident", "nogironligi",
]

SITE_CAPABILITIES = [
    {
        "slug": "tokenizatsiya",
        "title": "Tokenizatsiya",
        "category": "Asosiy tahlil",
        "desc": "Matnni so'z, son va tinish belgilariga avtomatik ajratadi. Har bir token alohida aniqlanadi va statistika hisoblanadi.",
        "image": "pipe-token.png",
        "icon": "bi-textarea-t",
        "icon_bg": "#e0f2fe",
        "icon_color": "#0284c7",
    },
    {
        "slug": "leksik-tahlil",
        "title": "Leksik tahlil",
        "category": "Asosiy tahlil",
        "desc": "Har bir so'zning o'zagi (lemma) va so'z turkumi — ot, fe'l, sifat — aniqlanadi.",
        "image": "pipe-lexical.png",
        "icon": "bi-card-list",
        "icon_bg": "#fef3c7",
        "icon_color": "#d97706",
    },
    {
        "slug": "morfologik-tahlil",
        "title": "Morfologik tahlil",
        "category": "Asosiy tahlil",
        "desc": "So'zni o'zak, prefiks, yasovchi, ko'plik, egalik va kelishik qo'shimchalariga rangli ajratadi.",
        "image": "pipe-morph.png",
        "icon": "bi-diagram-3",
        "icon_bg": "#ecfdf5",
        "icon_color": "#059669",
    },
    {
        "slug": "matn-tahlili",
        "title": "Matn tahlili",
        "category": "Asosiy tahlil",
        "desc": "Butun matnni tokenlarga bo'lib, har bir so'z uchun leksik va morfologik tahlil natijasini bir vaqtda ko'rsatadi.",
        "image": "showcase.png",
        "icon": "bi-card-text",
        "icon_bg": "#ede9fe",
        "icon_color": "#7c3aed",
    },
    {
        "slug": "taqqoslash",
        "title": "Taqqoslash",
        "category": "Statistika",
        "desc": "Tensor FSM modeli va lug'atga asoslangan segmentatsiya natijalarini yonma-yon solishtiradi.",
        "image": "feature-compare.png",
        "icon": "bi-layout-split",
        "icon_bg": "#ede9fe",
        "icon_color": "#6366f1",
    },
    {
        "slug": "hujjat-tahlili",
        "title": "Hujjat tahlili",
        "category": "Fayl bilan ishlash",
        "desc": "Katta hajmli matnli fayllarni qayta ishlab, har bir so'zni segmentlaydi va CSV jadval ko'rinishida natija beradi.",
        "image": "feature-batch.png",
        "icon": "bi-collection",
        "icon_bg": "#dcfce7",
        "icon_color": "#16a34a",
    },
    {
        "slug": "model-aniqlik",
        "title": "Model va aniqlik",
        "category": "Platforma",
        "desc": "Tensor FSM modeli va dataset bo'yicha aniqlik ko'rsatkichlari. So'z, holat aniqligi va FSM texnologiyasi haqida ma'lumot.",
        "image": "feature-train.png",
        "icon": "bi-cpu",
        "icon_bg": "#fee2e2",
        "icon_color": "#dc2626",
    },
    {
        "slug": "toliq-statistika",
        "title": "To'liq statistika",
        "category": "Statistika",
        "desc": "Model aniqligi, dataset hajmi, qo'shimchalar taqsimoti va tizim faolligi — barcha ko'rsatkichlar bir joyda.",
        "image": "feature-compare.png",
        "icon": "bi-bar-chart-line",
        "icon_bg": "#fce7f3",
        "icon_color": "#ec4899",
    },
]

# ── Decorator: admin login talab qiladi ─────────────────────────────────────
def _admin_required(view_func):
    def wrapper(request, *args, **kwargs):
        if not _is_admin(request):
            return redirect(f"/admin/?next={request.path}")
        return view_func(request, *args, **kwargs)
    wrapper.__name__ = view_func.__name__
    return wrapper


# ── Dashboard stats cache (modeldan hisoblangan) ────────────────────────────
_dashboard_stats_cache: dict = {}
_dashboard_stats_model_path: str = ""
_evaluate_cache: dict = {}
_evaluate_cache_key: str = ""


def _get_model_evaluate_result() -> dict | None:
    """Model va dataset bo'yicha baholash natijasini kesh bilan qaytaradi."""
    global _evaluate_cache, _evaluate_cache_key

    model = _get_model()
    if model is None:
        return None

    data_path = Path(_active_data_path or settings.DEFAULT_DATA_PATH)
    cache_key = f"{_active_model_path}|{data_path}"
    if _evaluate_cache_key == cache_key and _evaluate_cache:
        return _evaluate_cache

    if not data_path.exists():
        return None

    try:
        result = model.evaluate(str(data_path), fmt="auto")
        _evaluate_cache = {
            "result": result,
            "fsm_states": len(model.states),
            "dataset_name": data_path.name,
        }
        _evaluate_cache_key = cache_key
        return _evaluate_cache
    except Exception:
        return None


def _format_int(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _get_public_metrics() -> dict:
    """Ochiq sahifalar uchun model/dataset ko'rsatkichlari."""
    model = _get_model()
    ev = _get_model_evaluate_result()
    caps_count = len(SITE_CAPABILITIES)

    if ev:
        r = ev["result"]
        total = int(r.get("total_words", 0) or 0)
        w_acc = float(r.get("word_accuracy", 0) or 0)
        s_acc = float(r.get("state_accuracy", 0) or 0)
        f1 = float(r.get("boundary_f1", 0) or 0)
        total_display = _format_int(total)
        w_acc_pct = round(w_acc * 100, 1)
        return {
            "has_data": True,
            "total_words": total,
            "total_words_display": total_display,
            "word_accuracy": w_acc_pct,
            "word_accuracy_display": f"{w_acc_pct}%",
            "state_accuracy_display": f"{s_acc * 100:.1f}%",
            "boundary_f1_display": f"{f1 * 100:.1f}%",
            "fsm_states": ev["fsm_states"],
            "fsm_states_display": str(ev["fsm_states"]),
            "capabilities_count": caps_count,
            "pos_types": 6,
            "training_line": f"{total_display} ta so'z asosida o'qitilgan",
            "training_short": f"{total_display} ta o'quv misol",
            "accuracy_line": f"So'z aniqligi {w_acc_pct}%",
            "accuracy_short": f"So'z aniqligi {w_acc_pct}%",
            "model_desc": (
                f"{total_display} ta so'z asosida o'qitilgan Tensor FSM modeli. "
                f"So'z aniqligi {w_acc_pct}%, FSM texnologiyasi bilan ishlaydi."
            ),
        }

    fsm_states = len(model.states) if model else None
    fsm_display = str(fsm_states) if fsm_states is not None else "—"
    return {
        "has_data": False,
        "total_words": 0,
        "total_words_display": "—",
        "word_accuracy": None,
        "word_accuracy_display": "—",
        "state_accuracy_display": "—",
        "boundary_f1_display": "—",
        "fsm_states": fsm_states,
        "fsm_states_display": fsm_display,
        "capabilities_count": caps_count,
        "pos_types": 6,
        "training_line": "Model ma'lumotlari hozircha mavjud emas",
        "training_short": "O'quv bazasi yuklanmagan",
        "accuracy_line": "So'z aniqligi —",
        "accuracy_short": "So'z aniqligi —",
        "model_desc": "Tensor FSM modeli. Dataset yuklanganda ko'rsatkichlar avtomatik yangilanadi.",
    }


def _get_capabilities_for_display() -> list[dict]:
    """Imkoniyatlar ro'yxati — model statistikasi bilan dinamik tavsiflar."""
    metrics = _get_public_metrics()
    caps = []
    for cap in SITE_CAPABILITIES:
        item = dict(cap)
        if item["slug"] == "model-aniqlik":
            item["desc"] = metrics["model_desc"]
        caps.append(item)
    return caps


def _get_dashboard_stats() -> list[dict]:
    """Modeldan va datasetdan real statistikalarni hisoblaydi. Natijani keshda saqlaydi."""
    global _dashboard_stats_cache, _dashboard_stats_model_path

    model = _get_model()
    if model is None:
        return [
            {"val": "—", "lbl": "O'quv misollar", "icon": "bi-collection"},
            {"val": "—", "lbl": "So'z aniqligi",   "icon": "bi-check-circle"},
            {"val": "—", "lbl": "Holat aniqligi",  "icon": "bi-diagram-3"},
            {"val": "—", "lbl": "Boundary F1",     "icon": "bi-bar-chart-line"},
            {"val": "—", "lbl": "FSM holatlari", "icon": "bi-cpu"},
        ]

    if _dashboard_stats_model_path == _active_model_path and _dashboard_stats_cache:
        return _dashboard_stats_cache.get("stats", [])

    num_states = len(model.states)
    ev = _get_model_evaluate_result()

    if ev:
        result = ev["result"]
        total = result.get("total_words", 0)
        w_acc = result.get("word_accuracy", 0)
        s_acc = result.get("state_accuracy", 0)
        f1 = result.get("boundary_f1", 0)
        stats = [
            {"val": _format_int(total), "lbl": "O'quv misollar", "icon": "bi-collection"},
            {"val": f"{w_acc*100:.1f}%", "lbl": "So'z aniqligi", "icon": "bi-check-circle", "raw": w_acc},
            {"val": f"{s_acc*100:.1f}%", "lbl": "Holat aniqligi", "icon": "bi-diagram-3", "raw": s_acc},
            {"val": f"{f1*100:.1f}%", "lbl": "Boundary F1", "icon": "bi-bar-chart-line", "raw": f1},
            {"val": str(num_states), "lbl": "FSM holatlari", "icon": "bi-cpu"},
        ]
    else:
        stats = _fallback_stats(num_states)

    _dashboard_stats_cache = {"stats": stats}
    _dashboard_stats_model_path = _active_model_path
    return stats


def _fallback_stats(num_states: int) -> list[dict]:
    return [
        {"val": "—", "lbl": "O'quv misollar", "icon": "bi-collection"},
        {"val": "—", "lbl": "So'z aniqligi",   "icon": "bi-check-circle"},
        {"val": "—", "lbl": "Holat aniqligi",  "icon": "bi-diagram-3"},
        {"val": "—", "lbl": "Boundary F1",     "icon": "bi-bar-chart-line"},
        {"val": str(num_states), "lbl": "FSM holatlari", "icon": "bi-cpu"},
    ]


def _get_capability(slug: str) -> dict | None:
    return next((c for c in SITE_CAPABILITIES if c["slug"] == slug), None)


def _get_evaluate_metrics() -> dict | None:
    """Dataset bo'yicha model ko'rsatkichlarini qaytaradi."""
    ev = _get_model_evaluate_result()
    if ev is None:
        return None
    result = ev["result"]
    total = result.get("total_words", 0)
    return {
        "total_words": total,
        "total_words_display": _format_int(total),
        "word_accuracy": round(result.get("word_accuracy", 0) * 100, 1),
        "state_accuracy": round(result.get("state_accuracy", 0) * 100, 1),
        "boundary_f1": round(result.get("boundary_f1", 0) * 100, 1),
        "boundary_precision": round(result.get("boundary_precision", 0) * 100, 1),
        "boundary_recall": round(result.get("boundary_recall", 0) * 100, 1),
        "average_confidence": round(result.get("average_confidence", 0) * 100, 1),
        "fsm_states": ev["fsm_states"],
        "dataset_name": ev["dataset_name"],
    }


def index(request):
    """Bosh sahifa — foydalanuvchilar uchun to'liq landing sahifa."""
    ctx = _base_ctx(request)
    ctx["example_words"] = EXAMPLE_WORDS
    return render(request, "web/landing.html", ctx)


def imkoniyatlar_page(request):
    """Imkoniyatlar sahifasi — barcha platforma vositalari."""
    ctx = _base_ctx(request)
    ctx["capabilities"] = _get_capabilities_for_display()
    ctx["nav_capabilities"] = True
    return render(request, "web/imkoniyatlar.html", ctx)


def about_page(request):
    """Biz haqimizda sahifasi."""
    ctx = _base_ctx(request)
    ctx["nav_about"] = True
    return render(request, "web/biz-haqimizda.html", ctx)


def contact_page(request):
    """Aloqa sahifasi."""
    ctx = _base_ctx(request)
    ctx["nav_contact"] = True
    return render(request, "web/aloqa.html", ctx)


@csrf_exempt
@require_POST
def contact_submit(request):
    """Aloqa formasidan kelgan xabarni saqlaydi."""
    try:
        data = json.loads(request.body)
    except Exception:
        return JsonResponse({"error": "Noto'g'ri so'rov."}, status=400)

    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip()
    subject = (data.get("subject") or "").strip()
    message = (data.get("message") or "").strip()

    if not name or not email or not message:
        return JsonResponse({"error": "Ism, email va xabar maydonlari to'ldirilishi shart."}, status=400)
    if "@" not in email or len(email) < 5:
        return JsonResponse({"error": "Email manzil noto'g'ri."}, status=400)

    try:
        db_service.save_contact_message(name, email, subject, message)
    except Exception:
        return JsonResponse({"error": "Xabar saqlashda xatolik."}, status=500)

    return JsonResponse({"success": True, "message": "Xabaringiz qabul qilindi. Tez orada javob beramiz."})


def capability_page(request, slug):
    """Har bir imkoniyat uchun alohida ishchi sahifa."""
    if slug == "affiks-statistika":
        return redirect("/imkoniyatlar/toliq-statistika/")

    cap = _get_capability(slug)
    if cap is None:
        raise Http404("Imkoniyat topilmadi.")

    ctx = _base_ctx(request)
    ctx["capability"] = cap
    ctx["example_words"] = EXAMPLE_WORDS
    ctx["nav_capabilities"] = True

    if slug in ("model-aniqlik", "toliq-statistika"):
        ctx["stats"] = _get_dashboard_stats()
        ctx["metrics"] = _get_evaluate_metrics()

    template = f"web/capabilities/{slug}.html"
    return render(request, template, ctx)


def dashboard_redirect(request):
    """Eski /dashboard/ — admin panelga yo'naltirish."""
    if _is_admin(request):
        return redirect("/admin/dashboard/")
    return redirect("/admin/")


@_admin_required
def admin_home(request):
    """Admin dark panel — bosh sahifa (index + dashboard birlashgan)."""
    ctx = _base_ctx(request)
    ctx.update({
        "stats": _get_dashboard_stats(),
        "steps": [
            {"icon": "✍️", "title": "So'z kiritiladi",
             "desc": "Foydalanuvchi o'zbek tilidagi so'zni yoki matn parchasini kiritadi."},
            {"icon": "🔄", "title": "Tensor FSM ishlaydi",
             "desc": "Model harfma-harf o'tib, har bir harfni morfemaga tegishli holatga biriktiradi."},
            {"icon": "✂️", "title": "Segmentatsiya",
             "desc": "Holat ketma-ketligi asosida so'z morfemalariga ajratiladi."},
            {"icon": "📊", "title": "Natija ko'rsatiladi",
             "desc": "Har bir morfema turi rangli belgi bilan ko'rsatiladi, ishonchlilik hisoblanadi."},
        ],
    })
    return render(request, "web/admin/dashboard.html", ctx)


@_admin_required
def admin_analyze_page(request):
    ctx = _base_ctx(request)
    ctx["example_words"] = EXAMPLE_WORDS
    return render(request, "web/admin/analyze.html", ctx)


@_admin_required
def admin_compare_page(request):
    ctx = _base_ctx(request)
    ctx["example_words"] = EXAMPLE_WORDS
    return render(request, "web/admin/compare.html", ctx)


@_admin_required
def admin_evaluate_page(request):
    return render(request, "web/admin/evaluate.html", _base_ctx(request))


@_admin_required
def admin_train_page(request):
    return render(request, "web/admin/train.html", _base_ctx(request))


@_admin_required
def admin_batch_page(request):
    return render(request, "web/admin/batch.html", _base_ctx(request))


@_admin_required
def admin_model_info_page(request):
    """Model ichki jarayoni va to'liq ma'lumot sahifasi."""
    ctx = _base_ctx(request)
    model = _get_model()
    metrics = _get_public_metrics()
    info = {
        "fsm_states": len(model.states) if model else None,
        "alphabet_size": len(model.alphabet) if model else None,
        "model_name": Path(_active_model_path or settings.DEFAULT_MODEL_PATH).name,
        "dataset_name": Path(_active_data_path or settings.DEFAULT_DATA_PATH).name,
        "total_words_display": metrics.get("total_words_display", "—"),
        "word_accuracy_display": metrics.get("word_accuracy_display", "—"),
    }
    ctx["model_info"] = info
    return render(request, "web/admin/model-info.html", ctx)


@_admin_required
def admin_model_download(request):
    """Eng oxirgi faol model JSON faylini yuklab berish."""
    model_path = Path(_active_model_path or settings.DEFAULT_MODEL_PATH)
    if not model_path.exists():
        return HttpResponse("Model fayli topilmadi.", status=404)
    resp = HttpResponse(model_path.read_bytes(), content_type="application/json; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{model_path.name}"'
    return resp


@_admin_required
def admin_dataset_download(request):
    """Eng oxirgi faol dataset CSV faylini yuklab berish."""
    data_path = Path(_active_data_path or settings.DEFAULT_DATA_PATH)
    if not data_path.exists():
        return HttpResponse("Dataset topilmadi.", status=404)
    resp = HttpResponse(data_path.read_bytes(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{data_path.name}"'
    return resp


@_admin_required
def admin_database_download(request):
    """SQLite bazasini + oxirgi model/dataset bilan ZIP qilib yuklab berish."""
    model_path = _active_model_path or settings.DEFAULT_MODEL_PATH
    data_path = _active_data_path or settings.DEFAULT_DATA_PATH
    try:
        zip_bytes, zip_name = db_service.export_database_zip(_get_model(), model_path, data_path)
    except Exception as e:
        return HttpResponse(f"Eksport xatosi: {e}", status=500)
    resp = HttpResponse(zip_bytes, content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="{zip_name}"'
    return resp


@_admin_required
def admin_affixes_page(request):
    return render(request, "web/admin/affixes.html", _base_ctx(request))


@_admin_required
def admin_activity_page(request):
    return render(request, "web/admin/activity.html", _base_ctx(request))


def analyze_page(request):
    ctx = _base_ctx(request)
    ctx["example_words"] = EXAMPLE_WORDS
    return render(request, "web/analyze.html", ctx)


def compare_page(request):
    ctx = _base_ctx(request)
    ctx["example_words"] = EXAMPLE_WORDS
    return render(request, "web/compare.html", ctx)


def evaluate_page(request):
    return render(request, "web/evaluate.html", _base_ctx(request))


def train_page(request):
    return render(request, "web/train.html", _base_ctx(request))


def batch_page(request):
    return render(request, "web/batch.html", _base_ctx(request))


STATE_TAG_MAP = {
    "PREFIX": ("PREFIX", "PREFIX", "PX000", "PX000"),
    "STEM": ("STEM", "ROOT", "RT000", "RT000"),
    "DERIVATIONAL": ("DERIVATIONAL", "DER", "SF100", "SF100"),
    "PLURAL": ("PLURAL", "PL", "SF001", "SF001"),
    "POSSESSIVE": ("POSSESSIVE", "POSS", "SF020", "SF020"),
    "CASE": ("CASE", "CASE", "SF031", "SF031"),
}

POSS_DETAILS = {
    "im": ("P1SG", "SF012", "SF012"),
    "ing": ("P2SG", "SF012", "SF012"),
    "imiz": ("P1PL", "SF020", "SF020"),
    "ingiz": ("P2PL", "SF020", "SF020"),
    "i": ("P3SG", "SF020", "SF020"),
    "si": ("P3SG", "SF020", "SF020"),
    "lari": ("P3PL", "SF020", "SF020"),
}

CASE_DETAILS = {
    "ni": ("ACC", "SF031", "SF031"),
    "ning": ("GEN", "SF032", "SF032"),
    "ga": ("DAT", "SF035", "SF035"),
    "qa": ("DAT", "SF035", "SF035"),
    "ka": ("DAT", "SF035", "SF035"),
    "da": ("LOC", "SF037", "SF037"),
    "ta": ("LOC", "SF037", "SF037"),
    "dagi": ("LOC", "SF037", "SF037"),
    "dan": ("ABL", "SF039", "SF039"),
    "tan": ("ABL", "SF039", "SF039"),
    "bilan": ("INS", "SF040", "SF040"),
    "gacha": ("TERM", "SF041", "SF041"),
    "kacha": ("TERM", "SF041", "SF041"),
    "qacha": ("TERM", "SF041", "SF041"),
    "cha": ("EQU", "SF042", "SF042"),
    "dek": ("SIM", "SF043", "SF043"),
    "day": ("SIM", "SF043", "SF043"),
    "niki": ("POSREL", "SF044", "SF044"),
}

DERIVATIONAL_DETAILS = {
    "lik": ("ABSTRACT", "SF100", "SF100"),
    "liq": ("ABSTRACT", "SF100", "SF100"),
    "chi": ("AGENT", "SF101", "SF101"),
    "uvchi": ("AGENT", "SF102", "SF102"),
    "vchi": ("AGENT", "SF102", "SF102"),
    "la": ("VERB", "SF400", "SF400"),
    "lan": ("VERB", "SF401", "SF401"),
    "lash": ("VERB", "SF402", "SF402"),
    "ta": ("NUMERAL", "SF_NUM", "SF_NUM"),
    "tacha": ("NUMERAL", "SF_NUM", "SF_NUM"),
    "lab": ("NUMERAL", "SF_NUM", "SF_NUM"),
    "larcha": ("NUMERAL", "SF_NUM", "SF_NUM"),
    "ov": ("NUMERAL", "SF_NUM", "SF_NUM"),
    "ovlon": ("NUMERAL", "SF_NUM", "SF_NUM"),
    "ala": ("NUMERAL", "SF_NUM", "SF_NUM"),
    "tadan": ("NUMERAL", "SF_NUM", "SF_NUM"),
    # Tartib son qo'shimchalari
    "inchi": ("ORDINAL", "SF_ORD", "SF_ORD"),
    "nchi": ("ORDINAL", "SF_ORD", "SF_ORD"),
    "inchisi": ("ORDINAL", "SF_ORD", "SF_ORD"),
    "nchisi": ("ORDINAL", "SF_ORD", "SF_ORD"),
}

UZBEK_VOWELS = set("aeiouoʻo‘öüáéíóú'`")


def _segment_metadata(segment: str, index: int) -> tuple[str, str, str, str]:
    normalized_segment = normalize_text(segment)
    if index == 0:
        state = "PREFIX" if normalized_segment in PREFIXES else "STEM"
    elif normalized_segment in NUMERAL_SUFFIXES:
        state = "DERIVATIONAL"
    elif normalized_segment in PL_SUFFIXES:
        state = "PLURAL"
    elif normalized_segment in POSS_SUFFIXES:
        state = "POSSESSIVE"
    elif normalized_segment in CASE_SUFFIXES:
        state = "CASE"
    elif normalized_segment in DERIVATIONAL_SUFFIXES:
        state = "DERIVATIONAL"
    else:
        state = "STEM"

    tag, subtype, code, new_code = STATE_TAG_MAP.get(state, ("STEM", "ROOT", "RT000", "RT000"))
    if state == "POSSESSIVE":
        subtype, code, new_code = POSS_DETAILS.get(normalized_segment, (subtype, code, new_code))
    elif state == "CASE":
        subtype, code, new_code = CASE_DETAILS.get(normalized_segment, (subtype, code, new_code))
    elif state == "DERIVATIONAL":
        subtype, code, new_code = DERIVATIONAL_DETAILS.get(normalized_segment, (subtype, code, new_code))
    return tag, subtype, code, new_code


def _token_delete_reason(token: str, prediction: dict, threshold: float = 0.35) -> str:
    normalized = normalize_text(token)
    if not normalized:
        return "empty token"
    if any(char.isdigit() for char in normalized):
        return "contains digits"
    if not all(char.isalpha() or char in {"'", "-"} for char in normalized):
        return "contains unsupported chars"
    if len([char for char in normalized if char.isalpha()]) < 2:
        return "too short"
    if not any(char in UZBEK_VOWELS for char in normalized):
        return "no vowel pattern"
    if prediction.get("coverage", 0.0) < 0.75:
        return "low alphabet coverage"
    if prediction.get("final_confidence", 0.0) < threshold:
        return "low model confidence"
    single_stem_threshold = min(threshold + 0.20, 0.95)
    if len(prediction.get("segments", [])) == 1 and prediction.get("final_confidence", 0.0) < single_stem_threshold:
        return "unclear single-stem token"
    return ""


def _build_generated_row(token: str, token_index: int, prediction: dict, threshold: float = 0.35) -> dict:
    segments = prediction.get("segments", [])
    tags: list[str] = []
    subtypes: list[str] = []
    codes: list[str] = []
    new_codes: list[str] = []
    for index, segment in enumerate(segments):
        tag, subtype, code, new_code = _segment_metadata(segment, index)
        tags.append(tag)
        subtypes.append(subtype)
        codes.append(code)
        new_codes.append(new_code)

    reason = _token_delete_reason(token, prediction, threshold=threshold)
    action = "DELETE" if reason else "KEEP"
    return {
        "id": token_index,
        "username": "system",
        "token_index": token_index,
        "word": normalize_text(token),
        "action": action,
        "strategy": f"model-viterbi:{prediction.get('final_confidence', 0.0):.4f}",
        "segments": "|".join(segments),
        "tags": "|".join(tags),
        "subtypes": "|".join(subtypes),
        "codes": "|".join(codes),
        "new_codes": "|".join(new_codes),
        "comment": reason or "auto-generated from txt",
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }


def _save_generated_csv(rows: list[dict], save_path: Path) -> None:
    fieldnames = [
        "id", "username", "token_index", "word", "action", "strategy",
        "segments", "tags", "subtypes", "codes", "new_codes", "comment", "created_at",
    ]
    save_path.parent.mkdir(parents=True, exist_ok=True)
    with save_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


@csrf_exempt
@require_POST
def analyze(request):
    model = _get_model()
    if model is None:
        return JsonResponse({"error": "Model yuklanmagan. Avval modelni yuklang."}, status=400)

    try:
        data = json.loads(request.body)
        word = data.get("word", "").strip()
    except Exception:
        word = request.POST.get("word", "").strip()

    if not word:
        return JsonResponse({"error": "So'z kiritilmagan."}, status=400)

    try:
        prediction = model.decode_argmax(word)
        segments = prediction["segments"]
        _log_request("analyze")
        return JsonResponse({
            "word": word,
            "segments": segments,
            "segmented": " | ".join(segments),
            "confidence": round(prediction["final_confidence"], 4),
            "coverage": round(prediction["coverage"], 4),
            "segment_info": _build_segment_info(segments),
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


# ── Matn tahlili: tokenizatsiya + leksika + morfologiya ─────────────────────
# Token turlari: word (so'z), number (son), punct (tinish belgisi)
_TOKEN_RE = re.compile(r"[0-9]+|[^\W\d_]+(?:['’ʻ`\-][^\W\d_]+)*|[^\w\s]", re.UNICODE)
_SENTENCE_END_RE = re.compile(r"[.!?…]+")

# Leksik kategoriya (taxminiy) — morfemalardan kelib chiqib aniqlanadi
_VERB_SUFFIXES = {"la", "lan", "lash", "lashtir", "lantir", "in", "il", "dir", "tir", "ish"}
_ADJ_SUFFIXES = {"li", "siz", "iy", "viy", "roq", "simon", "dor", "mand", "namo", "bop", "vor", "nok"}


def _classify_token(token: str) -> str:
    if token.isdigit():
        return "number"
    if token[0].isalpha() or token[0] in "'’ʻ`":
        return "word"
    return "punct"


def _guess_lexical(segments: list[str]) -> tuple[str, str]:
    """Morfemalar asosida leksik kategoriyani (taxminiy) aniqlaydi."""
    if len(segments) <= 1:
        return ("stem", "So'z")
    suffixes = [normalize_text(s) for s in segments[1:]]
    if any(s in CASE_SUFFIXES for s in suffixes) or any(s in POSS_SUFFIXES for s in suffixes) \
            or any(s in PL_SUFFIXES for s in suffixes):
        return ("noun", "Ot")
    if any(s in _VERB_SUFFIXES for s in suffixes):
        return ("verb", "Fe'l")
    if any(s in _ADJ_SUFFIXES for s in suffixes):
        return ("adj", "Sifat")
    return ("stem", "So'z")


@csrf_exempt
@require_POST
def text_analyze(request):
    """Matnni tokenlarga ajratadi, har bir so'zni leksik va morfologik tahlil qiladi."""
    model = _get_model()
    if model is None:
        return JsonResponse({"error": "Model yuklanmagan. Avval modelni yuklang."}, status=400)

    try:
        data = json.loads(request.body)
        text = (data.get("text", "") or "").strip()
    except Exception:
        text = (request.POST.get("text", "") or "").strip()

    if not text:
        return JsonResponse({"error": "Matn kiritilmagan."}, status=400)

    # Juda katta matnlarni cheklash (himoya)
    if len(text) > 6000:
        text = text[:6000]

    raw_tokens = _TOKEN_RE.findall(text)
    if not raw_tokens:
        return JsonResponse({"error": "Matnda token topilmadi."}, status=400)

    tokens: list[dict] = []
    word_count = 0
    morpheme_count = 0
    unique_words: set[str] = set()
    cache: dict[str, dict] = {}

    for tok in raw_tokens:
        kind = _classify_token(tok)
        if kind != "word":
            tokens.append({"text": tok, "type": kind})
            continue

        word_count += 1
        norm = normalize_text(tok)
        unique_words.add(norm)

        if norm in cache:
            base = cache[norm]
        else:
            try:
                prediction = model.decode_argmax(norm)
                segments = prediction["segments"]
                lex_kind, lex_label = _guess_lexical(segments)
                base = {
                    "lemma": segments[0] if segments else norm,
                    "segments": segments,
                    "segment_info": _build_segment_info(segments),
                    "confidence": round(prediction["final_confidence"], 3),
                    "lex_kind": lex_kind,
                    "lex_label": lex_label,
                    "morphemes": len(segments),
                }
            except Exception:
                base = {
                    "lemma": norm, "segments": [norm],
                    "segment_info": _build_segment_info([norm]),
                    "confidence": 0.0, "lex_kind": "stem", "lex_label": "So'z",
                    "morphemes": 1,
                }
            cache[norm] = base

        morpheme_count += base["morphemes"]
        tokens.append({"text": tok, "type": "word", **base})

    sentence_count = len(_SENTENCE_END_RE.findall(text)) or (1 if word_count else 0)
    _log_request("analyze")

    return JsonResponse({
        "tokens": tokens,
        "stats": {
            "tokens": len(raw_tokens),
            "words": word_count,
            "unique": len(unique_words),
            "morphemes": morpheme_count,
            "sentences": sentence_count,
            "chars": len(text),
        },
    })


@csrf_exempt
@require_POST
def compare(request):
    model = _get_model()
    if model is None:
        return JsonResponse({"error": "Model yuklanmagan."}, status=400)

    try:
        data = json.loads(request.body)
        word = data.get("word", "").strip()
    except Exception:
        word = request.POST.get("word", "").strip()

    if not word:
        return JsonResponse({"error": "So'z kiritilmagan."}, status=400)

    try:
        prediction = model.decode_argmax(word)
        model_segs = prediction["segments"]
        lexicon_segs = _simple_lexicon_segment(word)
        same = model_segs == lexicon_segs
        _log_request("compare")
        return JsonResponse({
            "word": word,
            "model": {
                "segments": model_segs,
                "segmented": " | ".join(model_segs),
                "confidence": round(prediction["final_confidence"], 4),
                "info": _build_segment_info(model_segs),
            },
            "lexicon": {
                "segments": lexicon_segs,
                "segmented": " | ".join(lexicon_segs),
                "info": _build_segment_info(lexicon_segs),
            },
            "same": same,
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@csrf_exempt
@require_POST
def evaluate(request):
    model = _get_model()
    if model is None:
        return JsonResponse({"error": "Model yuklanmagan."}, status=400)

    try:
        data = json.loads(request.body)
        data_path = data.get("data_path", settings.DEFAULT_DATA_PATH)
    except Exception:
        data_path = settings.DEFAULT_DATA_PATH

    if not Path(data_path).exists():
        return JsonResponse({"error": f"Dataset topilmadi: {data_path}"}, status=400)

    try:
        metrics = model.evaluate(data_path, fmt="csv")
        return JsonResponse({
            "total_words": metrics["total_words"],
            "word_accuracy": round(metrics["word_accuracy"], 4),
            "state_accuracy": round(metrics["state_accuracy"], 4),
            "boundary_f1": round(metrics["boundary_f1"], 4),
            "boundary_precision": round(metrics["boundary_precision"], 4),
            "boundary_recall": round(metrics["boundary_recall"], 4),
            "average_confidence": round(metrics["average_confidence"], 4),
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@csrf_exempt
@require_POST
def train_view(request):
    try:
        data = json.loads(request.body)
        data_path = data.get("data_path", settings.DEFAULT_DATA_PATH)
        model_path = data.get("model_path", settings.DEFAULT_MODEL_PATH)
        alpha = float(data.get("alpha", 0.1))
        train_mode = (data.get("train_mode") or "replace").strip().lower()
    except Exception:
        return JsonResponse({"error": "Noto'g'ri parametrlar."}, status=400)

    if train_mode not in {"replace", "merge"}:
        return JsonResponse({"error": "Noto'g'ri train rejimi."}, status=400)

    if not Path(data_path).exists():
        return JsonResponse({"error": f"Dataset topilmadi: {data_path}"}, status=400)

    try:
        effective_data_path = Path(data_path)
        merge_stats: dict = {}
        if train_mode == "merge":
            base_data_path = _active_data_path or settings.DEFAULT_DATA_PATH
            if not Path(base_data_path).exists():
                return JsonResponse({"error": f"Asosiy dataset topilmadi: {base_data_path}"}, status=400)
            if Path(base_data_path).resolve() != Path(data_path).resolve():
                effective_data_path, merge_stats = _merge_dataset_paths(base_data_path, data_path)

        logs_dir = Path(settings.BASE_DIR) / "logs"
        logs_dir.mkdir(exist_ok=True)
        train_report: dict = {}
        fallback_log_path = logs_dir / f"fallback_{uuid.uuid4().hex[:8]}.csv"
        model = TensorFSM(alpha=alpha)
        model.fit(str(effective_data_path), fmt="csv", report=train_report, fallback_log_path=fallback_log_path)
        model.save(model_path)
        _load_model_from_path(model_path)
        _set_active_data_path(str(effective_data_path))

        metrics = None
        try:
            metrics = model.evaluate(str(effective_data_path), fmt="csv")
            db_service.sync_model_metrics(model, model_path, str(effective_data_path))
            db_service.sync_affix_stats(str(effective_data_path))
        except Exception:
            pass

        try:
            db_service.record_training(
                model_path=model_path,
                dataset_path=str(effective_data_path),
                train_mode=train_mode,
                alpha=alpha,
                sample_count=train_report.get("parsed_rows", model.metadata.get("samples", 0)),
                fallback_rows=train_report.get("fallback_rows", 0),
                metrics=metrics,
            )
        except Exception:
            pass

        return JsonResponse({
            "success": True,
            "model_path": model_path,
            "train_mode": train_mode,
            "data_path": str(effective_data_path),
            "sample_count": train_report.get("parsed_rows", model.metadata.get("samples", 0)),
            "fallback_rows": train_report.get("fallback_rows", 0),
            "fallback_log_path": str(fallback_log_path) if train_report.get("fallback_rows", 0) else "",
            "merge_stats": merge_stats,
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


# ── File upload endpoints ───────────────────────────────────────────────────
TRAIN_UPLOAD_COLS = ["word", "segments", "labels", "strategy", "tags", "subtypes", "codes", "new_codes"]


def _normalize_upload_row(row: dict) -> dict:
    lowered = {str(key).strip().lower(): (value or "").strip() for key, value in row.items()}
    return {
        "word": lowered.get("word", ""),
        "segments": lowered.get("segments", ""),
        "labels": lowered.get("labels", ""),
        "strategy": lowered.get("strategy", ""),
        "tags": lowered.get("tags", ""),
        "subtypes": lowered.get("subtypes", ""),
        "codes": lowered.get("codes", ""),
        "new_codes": lowered.get("new_codes", "") or lowered.get("new_code", ""),
    }


def _parse_trainable_csv(raw_bytes: bytes) -> tuple[list[dict], dict]:
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    fieldnames = [c.strip().lower() for c in (reader.fieldnames or [])]
    if not {"word", "segments"}.issubset(set(fieldnames)):
        raise ValueError("CSV da kamida word va segments ustunlari bo'lishi kerak.")

    total = 0
    empty_word = 0
    rows: list[dict] = []
    for raw_row in reader:
        total += 1
        row = _normalize_upload_row(raw_row)
        if not row["word"]:
            empty_word += 1
            continue
        rows.append(row)

    return rows, {
        "total": total,
        "deleted": 0,
        "empty_word": empty_word,
        "kept": len(rows),
        "orig_cols": fieldnames,
        "out_cols": TRAIN_UPLOAD_COLS,
    }


def _load_reference_segments(path: str | Path | None) -> dict[str, str]:
    reference_map: dict[str, Counter] = defaultdict(Counter)
    if not path:
        return {}

    ref_path = Path(path)
    if not ref_path.exists() or ref_path.suffix.lower() != ".csv":
        return {}

    try:
        with ref_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                word = normalize_text((row.get("word") or "").strip())
                segments = "|".join(split_pipe((row.get("segments") or "").strip()))
                if word and segments:
                    reference_map[word][segments] += 1
    except Exception:
        return {}

    return {
        word: sorted(counter.items(), key=lambda item: (-item[1], item[0]))[0][0]
        for word, counter in reference_map.items()
    }


def _detect_conflicts(rows: list[dict], reference_segments: dict[str, str]) -> dict:
    grouped: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        word = normalize_text(row.get("word", ""))
        segments = "|".join(split_pipe(row.get("segments", "")))
        if word and segments:
            grouped[word][segments] += 1

    conflicts = []
    conflict_rows = 0
    for word, variants in grouped.items():
        if len(variants) <= 1:
            continue

        total_rows = sum(variants.values())
        conflict_rows += total_rows
        reference_choice = reference_segments.get(word, "")
        majority_choice = sorted(variants.items(), key=lambda item: (-item[1], item[0]))[0][0]
        recommended_choice = reference_choice if reference_choice and reference_choice in variants else majority_choice
        recommended_mode = "reference_first" if reference_choice and reference_choice in variants else "majority_vote"
        conflicts.append({
            "word": word,
            "total_rows": total_rows,
            "recommended_mode": recommended_mode,
            "recommended_segments": recommended_choice,
            "variants": [
                {
                    "segments": segments,
                    "count": count,
                    "is_reference": segments == reference_choice,
                    "is_recommended": segments == recommended_choice,
                }
                for segments, count in sorted(variants.items(), key=lambda item: (-item[1], item[0]))
            ],
        })

    conflicts.sort(key=lambda item: (-item["total_rows"], item["word"]))
    return {
        "count": len(conflicts),
        "rows": conflict_rows,
        "preview": conflicts[:15],
    }


def _resolve_conflicts(rows: list[dict], mode: str, reference_segments: dict[str, str]) -> tuple[list[dict], dict]:
    grouped: dict[str, Counter] = defaultdict(Counter)
    normalized_rows = []
    for row in rows:
        word = normalize_text(row.get("word", ""))
        segments = "|".join(split_pipe(row.get("segments", "")))
        row_copy = dict(row)
        row_copy["_norm_word"] = word
        row_copy["_segments_key"] = segments
        normalized_rows.append(row_copy)
        if word and segments:
            grouped[word][segments] += 1

    conflict_words = {word for word, variants in grouped.items() if len(variants) > 1}
    chosen_segments: dict[str, str] = {}
    for word in conflict_words:
        variants = grouped[word]
        if mode == "reference_first":
            reference_choice = reference_segments.get(word, "")
            if reference_choice and reference_choice in variants:
                chosen_segments[word] = reference_choice
                continue
        chosen_segments[word] = sorted(variants.items(), key=lambda item: (-item[1], item[0]))[0][0]

    resolved_rows: list[dict] = []
    removed_rows = 0
    resolved_by_reference = 0
    for word in conflict_words:
        if mode == "reference_first" and reference_segments.get(word) == chosen_segments.get(word):
            resolved_by_reference += 1

    for row in normalized_rows:
        if row["_norm_word"] in conflict_words:
            if mode == "remove_conflicts":
                removed_rows += 1
                continue
            if row["_segments_key"] != chosen_segments[row["_norm_word"]]:
                removed_rows += 1
                continue
        resolved_rows.append({key: row.get(key, "") for key in TRAIN_UPLOAD_COLS})

    return resolved_rows, {
        "mode": mode,
        "conflict_words": len(conflict_words),
        "removed_rows": removed_rows,
        "kept_rows": len(resolved_rows),
        "resolved_by_reference": resolved_by_reference,
    }


def _save_uploaded_rows(rows: list[dict], save_path: Path) -> None:
    with save_path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=TRAIN_UPLOAD_COLS)
        writer.writeheader()
        writer.writerows([{key: row.get(key, "") for key in TRAIN_UPLOAD_COLS} for row in rows])


def _read_trainable_rows(path: str | Path) -> list[dict]:
    csv_path = Path(path)
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows: list[dict] = []
        for raw_row in reader:
            row = _normalize_upload_row(raw_row)
            if row["word"]:
                rows.append(row)
        return rows


def _merge_dataset_paths(base_path: str | Path, extra_path: str | Path) -> tuple[Path, dict]:
    base_rows = _read_trainable_rows(base_path)
    extra_rows = _read_trainable_rows(extra_path)

    merged_rows: list[dict] = []
    seen: set[tuple[str, ...]] = set()
    duplicate_rows = 0
    for row in [*base_rows, *extra_rows]:
        key = tuple((row.get(col, "") or "").strip() for col in TRAIN_UPLOAD_COLS)
        if key in seen:
            duplicate_rows += 1
            continue
        seen.add(key)
        merged_rows.append({col: row.get(col, "") for col in TRAIN_UPLOAD_COLS})

    merged_name = f"merged_{Path(base_path).stem}_{Path(extra_path).stem}.csv"
    merged_path = Path(settings.BASE_DIR) / "data" / merged_name
    _save_uploaded_rows(merged_rows, merged_path)
    return merged_path, {
        "base_rows": len(base_rows),
        "extra_rows": len(extra_rows),
        "merged_rows": len(merged_rows),
        "duplicate_rows": duplicate_rows,
    }


@csrf_exempt
def upload_dataset(request):
    """CSV dataset faylini data/ papkasiga yuklash.

    Admin formatidagi CSV (action ustuni bor bo'lsa) avtomatik tozalanadi:
    - action=DELETE qatorlar o'chiriladi
    - ortiqcha ustunlar (id, username, token_index, comment, created_at) olib tashlanadi
    - tozalangan fayl *_cleaned.csv nomi bilan saqlanadi
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST talab qilinadi."}, status=405)

    global _active_data_path
    f = request.FILES.get("file")
    if not f:
        return JsonResponse({"error": "Fayl tanlanmagan."}, status=400)

    if not f.name.lower().endswith(".csv"):
        return JsonResponse({"error": "Faqat CSV fayl yuklanadi."}, status=400)

    raw = b"".join(f.chunks())
    save_dir = Path(settings.BASE_DIR) / "data"
    save_dir.mkdir(exist_ok=True)

    # Admin CSV ekanligini aniqlash (action ustuni bor bo'lsa)
    try:
        peek_text = raw.decode("utf-8-sig", errors="replace").split("\n", 1)[0]
        peek_cols = [c.strip().lower() for c in peek_text.split(",")]
        is_admin_csv = "action" in peek_cols
    except Exception:
        is_admin_csv = False

    try:
        rows, stats = _clean_admin_csv(raw) if is_admin_csv else _parse_trainable_csv(raw)
    except Exception as e:
        return JsonResponse({"error": f"CSV tozalashda xato: {e}"}, status=400)

    base_name = f.name.rsplit(".", 1)[0]
    reference_map = _load_reference_segments(_active_data_path or settings.DEFAULT_DATA_PATH)
    conflicts = _detect_conflicts(rows, reference_map)

    if conflicts["count"] > 0:
        session_id = uuid.uuid4().hex
        _upload_sessions[session_id] = {
            "rows": rows,
            "stats": stats,
            "cleaned": is_admin_csv,
            "base_name": base_name,
            "reference_segments": reference_map,
        }
        return JsonResponse({
            "needs_resolution": True,
            "session_id": session_id,
            "cleaned": is_admin_csv,
            "stats": stats,
            "conflicts": conflicts,
        })

    final_name = f"{base_name}{'_cleaned' if is_admin_csv else ''}.csv"
    save_path = save_dir / final_name
    _save_uploaded_rows(rows, save_path)
    _set_active_data_path(str(save_path))
    return JsonResponse({
        "path": str(save_path),
        "name": save_path.name,
        "size": save_path.stat().st_size,
        "cleaned": is_admin_csv,
        "stats": stats,
        "needs_resolution": False,
    })


@csrf_exempt
@require_POST
def resolve_uploaded_dataset(request):
    global _active_data_path
    try:
        data = json.loads(request.body)
        session_id = data.get("session_id", "").strip()
        mode = data.get("mode", "").strip()
    except Exception:
        return JsonResponse({"error": "Noto'g'ri so'rov."}, status=400)

    if session_id not in _upload_sessions:
        return JsonResponse({"error": "Session topilmadi. Faylni qayta yuklang."}, status=400)
    if mode not in {"remove_conflicts", "majority_vote", "reference_first"}:
        return JsonResponse({"error": "Noto'g'ri conflict mode."}, status=400)

    session = _upload_sessions.pop(session_id)
    resolved_rows, resolution = _resolve_conflicts(session["rows"], mode, session["reference_segments"])

    save_dir = Path(settings.BASE_DIR) / "data"
    save_dir.mkdir(exist_ok=True)
    suffix = {
        "remove_conflicts": "_conflicts_removed.csv",
        "majority_vote": "_conflicts_majority.csv",
        "reference_first": "_conflicts_reference.csv",
    }[mode]
    save_path = save_dir / f"{session['base_name']}{suffix}"
    _save_uploaded_rows(resolved_rows, save_path)
    _set_active_data_path(str(save_path))

    return JsonResponse({
        "success": True,
        "path": str(save_path),
        "name": save_path.name,
        "size": save_path.stat().st_size,
        "cleaned": session["cleaned"],
        "stats": session["stats"],
        "resolution": resolution,
    })


@csrf_exempt
@require_POST
def batch_segment_tokens(request):
    model = _get_model()
    if model is None:
        return JsonResponse({"error": "Model yuklanmagan. Avval modelni yuklang."}, status=400)

    txt_file = request.FILES.get("file")
    if not txt_file:
        return JsonResponse({"error": "TXT yoki TSV fayl tanlanmagan."}, status=400)
    fname_lower = txt_file.name.lower()
    is_tsv = fname_lower.endswith(".tsv")
    if not (fname_lower.endswith(".txt") or is_tsv):
        return JsonResponse({"error": "Faqat .txt yoki .tsv fayl yuklanadi."}, status=400)

    raw_text = b"".join(txt_file.chunks()).decode("utf-8-sig", errors="replace")
    if is_tsv:
        # TSV: birinchi qator sarlavha — "word" ustunini yoki 2-ustunni ishlatadi
        lines = raw_text.splitlines()
        word_col = 1  # default: 2-ustun (index 1)
        start_line = 0
        if lines:
            headers = [h.strip().lower() for h in lines[0].split("\t")]
            if "word" in headers:
                word_col = headers.index("word")
                start_line = 1  # sarlavha qatorini o'tkazib yuborish
            elif len(headers) > 1:
                start_line = 1  # sarlavha qatori bor deb faraz qilamiz
        tokens = [
            parts[word_col].strip()
            for line in lines[start_line:]
            if (parts := line.split("\t")) and len(parts) > word_col and parts[word_col].strip()
        ]
    else:
        tokens = [line.strip() for line in raw_text.splitlines() if line.strip()]
    if not tokens:
        return JsonResponse({"error": "TXT faylda token topilmadi."}, status=400)

    try:
        threshold = float(request.POST.get("threshold", 0.35))
        threshold = max(0.0, min(1.0, threshold))
    except (ValueError, TypeError):
        threshold = 0.35

    rows: list[dict] = []
    delete_count = 0
    preview: list[dict] = []
    for token_index, token in enumerate(tokens, start=1):
        prediction = model.decode_argmax(token)
        row = _build_generated_row(token, token_index, prediction, threshold=threshold)
        rows.append(row)
        if row["action"] == "DELETE":
            delete_count += 1
        if len(preview) < 50:
            preview.append({
                "word": row["word"],
                "action": row["action"],
                "segments": row["segments"],
                "tags": row["tags"],
                "subtypes": row["subtypes"],
                "codes": row["codes"],
                "comment": row["comment"],
            })

    export_id = uuid.uuid4().hex
    save_dir = Path(settings.BASE_DIR) / "data" / "generated"
    out_name = f"{Path(txt_file.name).stem}_segmented.csv"
    save_path = save_dir / out_name
    _save_generated_csv(rows, save_path)
    _generated_exports[export_id] = save_path
    try:
        db_service.register_export(
            export_id,
            save_path,
            original_name=out_name,
            total_tokens=len(tokens),
            keep_tokens=len(tokens) - delete_count,
            delete_tokens=delete_count,
        )
    except Exception:
        pass
    _log_request("batch")

    return JsonResponse({
        "success": True,
        "export_id": export_id,
        "path": str(save_path),
        "name": save_path.name,
        "total_tokens": len(tokens),
        "keep_tokens": len(tokens) - delete_count,
        "delete_tokens": delete_count,
        "preview": preview,
        "download_url": f"/api/batch/download/?export_id={export_id}",
    })


def activity_data(request):
    """Oxirgi 30 kunlik faollik logini JSON qaytaradi."""
    try:
        days = db_service.get_activity_days(30)
    except Exception:
        days = []
    return JsonResponse({"days": days})


def affix_stats(request):
    """Datasetdagi haqiqiy affix statistikasini qaytaradi (SQLite + CSV)."""
    data_path = Path(_active_data_path or settings.DEFAULT_DATA_PATH)
    if not data_path.exists():
        return JsonResponse({"error": "Dataset topilmadi"}, status=404)

    try:
        cached = db_service.get_affix_categories_from_db(str(data_path))
        if cached:
            categories = cached
            total = sum(c["count"] for c in categories) or 1
        else:
            _, categories, _ = db_service.compute_affix_stats(data_path)
            total = sum(c["count"] for c in categories) or 1
            try:
                db_service.sync_affix_stats(str(data_path))
            except Exception:
                pass
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

    return JsonResponse({"total": total, "categories": categories, "dataset": data_path.name})


def batch_download(request):
    export_id = request.GET.get("export_id", "").strip()
    code = request.GET.get("code", "").strip()

    if code != settings.CSV_DOWNLOAD_CODE:
        return HttpResponse("Yuklab olish kodi noto'g'ri yoki kiritilmagan.", status=403)

    export_path = None
    if export_id in _generated_exports:
        export_path = _generated_exports[export_id]
    if export_path is None:
        export_path = db_service.get_export_path(export_id)
    if export_path is None or not export_path.exists():
        return HttpResponse("Fayl topilmadi.", status=404)

    resp = HttpResponse(export_path.read_bytes(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{export_path.name}"'
    return resp


@csrf_exempt
def upload_model(request):
    """JSON model faylini web/ml/ papkasiga yuklash"""
    if request.method != "POST":
        return JsonResponse({"error": "POST talab qilinadi."}, status=405)

    f = request.FILES.get("file")
    if not f:
        return JsonResponse({"error": "Fayl tanlanmagan."}, status=400)

    if not f.name.lower().endswith(".json"):
        return JsonResponse({"error": "Faqat JSON fayl yuklanadi."}, status=400)

    save_dir = Path(settings.BASE_DIR) / "web" / "ml"
    save_dir.mkdir(exist_ok=True)
    save_path = save_dir / f.name

    with open(save_path, "wb") as out:
        for chunk in f.chunks():
            out.write(chunk)

    return JsonResponse({"path": str(save_path), "name": f.name, "size": f.size})


@csrf_exempt
def load_model_file(request):
    """Yuklangan yoki mavjud JSON modelni xotiraga yuklash"""
    if request.method != "POST":
        return JsonResponse({"error": "POST talab qilinadi."}, status=405)

    try:
        data = json.loads(request.body)
        model_path = data.get("model_path", "").strip()
    except Exception:
        return JsonResponse({"error": "Noto'g'ri so'rov."}, status=400)

    if not model_path:
        return JsonResponse({"error": "Model yo'li berilmagan."}, status=400)

    if not Path(model_path).exists():
        return JsonResponse({"error": f"Model topilmadi: {model_path}"}, status=400)

    try:
        _load_model_from_path(model_path)
        return JsonResponse({"success": True, "model_path": model_path})
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


# ── Admin CSV tozalash (prepare) ────────────────────────────────────────────

# Vaqtincha saqlanadigan tozalangan fayllar: session_id → Path
_prepared_files: dict[str, Path] = {}

# Admin CSV dagi kerakli ustunlar
KEEP_COLS = ["word", "segments", "labels", "strategy", "tags", "subtypes", "codes", "new_codes"]
# action ustunida o'chirish belgisi
DELETE_ACTIONS = {"delete", "Delete", "DELETE"}


def _clean_admin_csv(raw_bytes: bytes) -> tuple[list[dict], dict]:
    """Admin formatidagi CSV ni o'qib tozalaydi.

    Qaytaradi: (tozalangan qatorlar, statistika)
    """
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    all_cols = [c.strip().lower() for c in (reader.fieldnames or [])]

    # Ustun nomlarini kichik harfga normalize qilish uchun mapping
    def norm(row: dict) -> dict:
        return {k.strip().lower(): (v or "").strip() for k, v in row.items()}

    total = 0
    deleted = 0
    empty_word = 0
    kept_rows: list[dict] = []

    for raw_row in reader:
        total += 1
        row = norm(raw_row)

        # DELETE qatorlarni o'chirish
        action_val = row.get("action", "").strip()
        if action_val in DELETE_ACTIONS:
            deleted += 1
            continue

        # Bo'sh so'zlarni o'tkazib yuborish
        word = row.get("word", "").strip()
        if not word:
            empty_word += 1
            continue

        # Faqat kerakli ustunlarni saqlash
        # new_code / new_codes nomini moslashtirish
        new_codes = row.get("new_codes", "") or row.get("new_code", "")
        kept_rows.append({
            "word":      word,
            "segments":  row.get("segments", ""),
            "labels":    row.get("labels", ""),
            "strategy":  row.get("strategy", ""),
            "tags":      row.get("tags", ""),
            "subtypes":  row.get("subtypes", ""),
            "codes":     row.get("codes", ""),
            "new_codes": new_codes,
        })

    stats = {
        "total":       total,
        "deleted":     deleted,
        "empty_word":  empty_word,
        "kept":        len(kept_rows),
        "orig_cols":   all_cols,
        "out_cols":    KEEP_COLS,
    }
    return kept_rows, stats


def prepare_page(request):
    return render(request, "web/prepare.html", _base_ctx(request))


@csrf_exempt
def prepare_upload(request):
    """Admin CSV faylini yuklash va tozalash natijasini preview qilish."""
    if request.method != "POST":
        return JsonResponse({"error": "POST talab qilinadi."}, status=405)

    f = request.FILES.get("file")
    if not f:
        return JsonResponse({"error": "Fayl tanlanmagan."}, status=400)
    if not f.name.lower().endswith(".csv"):
        return JsonResponse({"error": "Faqat CSV fayl yuklanadi."}, status=400)

    try:
        raw = b"".join(f.chunks())
        rows, stats = _clean_admin_csv(raw)
    except Exception as e:
        return JsonResponse({"error": f"CSV o'qishda xato: {e}"}, status=400)

    # Tozalangan faylni vaqtinchalik saqlash
    session_id = uuid.uuid4().hex
    tmp_dir = Path(tempfile.gettempdir()) / "uzbekmorph"
    tmp_dir.mkdir(exist_ok=True)
    tmp_path = tmp_dir / f"prepared_{session_id}.csv"

    with open(tmp_path, "w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=KEEP_COLS)
        writer.writeheader()
        writer.writerows(rows)

    _prepared_files[session_id] = tmp_path

    # Preview: dastlabki 10 qator
    preview = rows[:10]

    return JsonResponse({
        "session_id": session_id,
        "stats": stats,
        "preview": preview,
        "orig_name": f.name,
    })


@csrf_exempt
def prepare_clean(request):
    """Tozalangan faylni data/ papkasiga saqlash va yo'lini qaytarish."""
    if request.method != "POST":
        return JsonResponse({"error": "POST talab qilinadi."}, status=405)

    try:
        data = json.loads(request.body)
        session_id = data.get("session_id", "").strip()
        out_name = data.get("out_name", "").strip() or "admin_cleaned.csv"
    except Exception:
        return JsonResponse({"error": "Noto'g'ri so'rov."}, status=400)

    if session_id not in _prepared_files:
        return JsonResponse({"error": "Session topilmadi. Faylni qayta yuklang."}, status=400)

    tmp_path = _prepared_files[session_id]
    if not tmp_path.exists():
        return JsonResponse({"error": "Vaqtinchalik fayl yo'q. Faylni qayta yuklang."}, status=400)

    if not out_name.endswith(".csv"):
        out_name += ".csv"

    save_dir = Path(settings.BASE_DIR) / "data"
    save_dir.mkdir(exist_ok=True)
    save_path = save_dir / out_name

    import shutil
    shutil.copy2(tmp_path, save_path)

    return JsonResponse({
        "success": True,
        "saved_path": str(save_path),
        "relative_path": f"data/{out_name}",
    })


@csrf_exempt
def prepare_download(request):
    """Tozalangan faylni brauzerga yuklab berish."""
    session_id = request.GET.get("session_id", "").strip()
    if not session_id or session_id not in _prepared_files:
        return HttpResponse("Fayl topilmadi.", status=404)

    tmp_path = _prepared_files[session_id]
    if not tmp_path.exists():
        return HttpResponse("Fayl yo'q.", status=404)

    content = tmp_path.read_bytes()
    resp = HttpResponse(content, content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="prepared_dataset.csv"'
    return resp
