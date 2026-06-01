"""SQLite xizmat qatlami — JSON dan migratsiya, sinxronizatsiya, eksport."""
from __future__ import annotations

from collections import defaultdict
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from web.models import (
    ActivityLog,
    AffixCategoryStat,
    AffixDetail,
    ContactMessage,
    GeneratedExport,
    ModelMetricsSnapshot,
    RuntimeState,
    TrainingRecord,
)

PERSON_SUBS = {"P1SG", "P2SG", "P3SG", "P1PL", "P2PL", "P3PL", "N"}
SKIP_TAGS = {"ROOT", "STEM", "UNKNOWN", "ADJECTIVE", "NUMERAL", ""}

AFFIX_CATEGORIES = [
    ("kelishik", "Kelishik", "#10b981"),
    ("egalik", "Egalik", "#6366f1"),
    ("koplik", "Ko'plik", "#f59e0b"),
    ("yasalish", "Yasalish", "#8b5cf6"),
    ("boshqa", "Fe'l shakli", "#06b6d4"),
    ("shaxs_son", "Shaxs-son", "#ec4899"),
    ("prefiks", "Prefiks", "#f87171"),
]


def _data_dir() -> Path:
    return Path(settings.BASE_DIR) / "data"


def _runtime_json_path() -> Path:
    return _data_dir() / "runtime_state.json"


def _activity_json_path() -> Path:
    return _data_dir() / "activity_log.json"


def _contact_json_path() -> Path:
    return _data_dir() / "contact_messages.json"


def _classify_tag(tag: str, sub: str) -> str:
    if tag == "CASE":
        return "kelishik"
    if tag == "POSSESSIVE":
        return "egalik"
    if tag in ("VERB", "INFLECTION") and sub == "PL":
        return "koplik"
    if tag in ("VERB", "INFLECTION") and sub in PERSON_SUBS:
        return "shaxs_son"
    if tag == "DERIVATIONAL":
        return "yasalish"
    if tag == "PREFIX":
        return "prefiks"
    return "boshqa"


def migrate_json_to_db() -> None:
    """Birinchi ishga tushirishda JSON ma'lumotlarni SQLite ga ko'chiradi."""
    state_path = _runtime_json_path()
    if state_path.exists():
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            obj = RuntimeState.get_singleton()
            if data.get("active_model_path"):
                obj.active_model_path = data["active_model_path"]
            if data.get("active_data_path"):
                obj.active_data_path = data["active_data_path"]
            obj.save()
        except Exception:
            pass

    act_path = _activity_json_path()
    if act_path.exists():
        try:
            log = json.loads(act_path.read_text(encoding="utf-8"))
            for day_str, entry in log.items():
                try:
                    d = datetime.strptime(day_str, "%Y-%m-%d").date()
                except ValueError:
                    continue
                ActivityLog.objects.update_or_create(
                    date=d,
                    defaults={
                        "total": entry.get("total", 0),
                        "analyze": entry.get("analyze", 0),
                        "compare": entry.get("compare", 0),
                        "batch": entry.get("batch", 0),
                    },
                )
        except Exception:
            pass

    contact_path = _contact_json_path()
    if contact_path.exists() and not ContactMessage.objects.exists():
        try:
            messages = json.loads(contact_path.read_text(encoding="utf-8"))
            for msg in messages:
                created = msg.get("created_at")
                obj = ContactMessage(
                    name=msg.get("name", ""),
                    email=msg.get("email", ""),
                    subject=msg.get("subject") or "Umumiy savol",
                    message=msg.get("message", ""),
                )
                obj.save()
                if created:
                    try:
                        dt = datetime.fromisoformat(created)
                        ContactMessage.objects.filter(pk=obj.pk).update(created_at=dt)
                    except Exception:
                        pass
        except Exception:
            pass


def load_runtime_paths() -> dict:
    migrate_json_to_db()
    obj = RuntimeState.get_singleton()
    return {
        "active_model_path": obj.active_model_path or settings.DEFAULT_MODEL_PATH,
        "active_data_path": obj.active_data_path or settings.DEFAULT_DATA_PATH,
    }


def save_runtime_paths(model_path: str, data_path: str) -> None:
    obj = RuntimeState.get_singleton()
    obj.active_model_path = str(model_path)
    obj.active_data_path = str(data_path)
    obj.save()
    _runtime_json_path().parent.mkdir(exist_ok=True)
    _runtime_json_path().write_text(
        json.dumps(
            {"active_model_path": obj.active_model_path, "active_data_path": obj.active_data_path},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def log_activity(action: str = "analyze") -> None:
    today = timezone.localdate()
    with transaction.atomic():
        row, _ = ActivityLog.objects.select_for_update().get_or_create(date=today)
        row.total += 1
        if action in ("analyze", "compare", "batch"):
            setattr(row, action, getattr(row, action) + 1)
        row.save()


def get_activity_days(days: int = 30) -> list[dict]:
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    rows = {r.date: r for r in ActivityLog.objects.filter(date__gte=start, date__lte=today)}
    result = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        entry = rows.get(d)
        result.append({
            "date": d.strftime("%Y-%m-%d"),
            "total": entry.total if entry else 0,
            "analyze": entry.analyze if entry else 0,
            "compare": entry.compare if entry else 0,
            "batch": entry.batch if entry else 0,
        })
    return result


def save_contact_message(name: str, email: str, subject: str, message: str) -> ContactMessage:
    return ContactMessage.objects.create(
        name=name,
        email=email,
        subject=subject or "Umumiy savol",
        message=message,
    )


def register_export(
    export_id: str,
    file_path: Path,
    *,
    original_name: str = "",
    total_tokens: int = 0,
    keep_tokens: int = 0,
    delete_tokens: int = 0,
) -> GeneratedExport:
    return GeneratedExport.objects.create(
        export_id=export_id,
        file_path=str(file_path),
        original_name=original_name or file_path.name,
        total_tokens=total_tokens,
        keep_tokens=keep_tokens,
        delete_tokens=delete_tokens,
    )


def get_export_path(export_id: str) -> Path | None:
    try:
        row = GeneratedExport.objects.get(export_id=export_id)
    except GeneratedExport.DoesNotExist:
        return None
    path = Path(row.file_path)
    return path if path.exists() else None


def record_training(
    *,
    model_path: str,
    dataset_path: str,
    train_mode: str,
    alpha: float,
    sample_count: int,
    fallback_rows: int,
    metrics: dict | None = None,
) -> TrainingRecord:
    m = metrics or {}
    return TrainingRecord.objects.create(
        model_path=model_path,
        dataset_path=dataset_path,
        train_mode=train_mode,
        alpha=alpha,
        sample_count=sample_count,
        fallback_rows=fallback_rows,
        word_accuracy=m.get("word_accuracy"),
        state_accuracy=m.get("state_accuracy"),
        boundary_f1=m.get("boundary_f1"),
    )


def compute_affix_stats(data_path: Path) -> tuple[dict[str, int], list[dict], dict[tuple, int]]:
    cats: dict[str, int] = {k: 0 for k, _, _ in AFFIX_CATEGORIES}
    details: dict[tuple, int] = defaultdict(int)

    with open(data_path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            tags = [t.strip() for t in row.get("tags", "").split("|") if t.strip() not in SKIP_TAGS]
            subs = [s.strip() for s in row.get("subtypes", "").split("|") if s.strip()]
            segments = [s.strip() for s in row.get("segments", "").split("|") if s.strip()]
            for i, tag in enumerate(tags):
                sub = subs[i] if i < len(subs) else ""
                cat = _classify_tag(tag, sub)
                cats[cat] = cats.get(cat, 0) + 1
                affix_text = segments[i] if i < len(segments) else ""
                if affix_text and i > 0:
                    key = (affix_text, tag, sub, cat)
                    details[key] = details.get(key, 0) + 1

    total = sum(cats.values()) or 1
    categories = []
    for key, label, color in AFFIX_CATEGORIES:
        count = cats.get(key, 0)
        categories.append({
            "key": key,
            "label": label,
            "count": count,
            "pct": round(count / total * 100, 1),
            "color": color,
        })
    categories.sort(key=lambda x: -x["count"])
    return cats, categories, details


def sync_affix_stats(data_path: str) -> list[dict]:
    path = Path(data_path)
    if not path.exists():
        return []
    _, categories, details = compute_affix_stats(path)
    ds = str(path.resolve())
    AffixCategoryStat.objects.filter(dataset_path=ds).delete()
    AffixDetail.objects.filter(dataset_path=ds).delete()
    for cat in categories:
        AffixCategoryStat.objects.create(
            dataset_path=ds,
            category_key=cat["key"],
            label=cat["label"],
            count=cat["count"],
            pct=cat["pct"],
            color=cat["color"],
        )
    bulk = []
    for (affix_text, tag, sub, category), count in details.items():
        bulk.append(
            AffixDetail(
                dataset_path=ds,
                affix_text=affix_text,
                tag=tag,
                subtype=sub,
                category=category,
                count=count,
            )
        )
    if bulk:
        AffixDetail.objects.bulk_create(bulk, batch_size=500)
    return categories


def sync_model_metrics(model, model_path: str, data_path: str) -> ModelMetricsSnapshot | None:
    if model is None:
        return None
    path = Path(data_path)
    if not path.exists():
        return None
    try:
        metrics = model.evaluate(str(path), fmt="csv")
    except Exception:
        return None

    ModelMetricsSnapshot.objects.filter(is_active=True).update(is_active=False)
    snap = ModelMetricsSnapshot.objects.create(
        model_path=str(Path(model_path).resolve()),
        dataset_path=str(path.resolve()),
        model_name=Path(model_path).name,
        dataset_name=path.name,
        total_words=metrics.get("total_words", 0),
        word_accuracy=round(metrics.get("word_accuracy", 0), 4),
        state_accuracy=round(metrics.get("state_accuracy", 0), 4),
        boundary_f1=round(metrics.get("boundary_f1", 0), 4),
        boundary_precision=round(metrics.get("boundary_precision", 0), 4),
        boundary_recall=round(metrics.get("boundary_recall", 0), 4),
        average_confidence=round(metrics.get("average_confidence", 0), 4),
        fsm_states=len(model.states),
        alphabet_size=len(model.alphabet),
        is_active=True,
    )
    return snap


def get_active_metrics() -> ModelMetricsSnapshot | None:
    return ModelMetricsSnapshot.objects.filter(is_active=True).first()


def get_affix_categories_from_db(data_path: str) -> list[dict] | None:
    ds = str(Path(data_path).resolve())
    rows = AffixCategoryStat.objects.filter(dataset_path=ds).order_by("-count")
    if not rows.exists():
        return None
    return [
        {
            "key": r.category_key,
            "label": r.label,
            "count": r.count,
            "pct": r.pct,
            "color": r.color,
        }
        for r in rows
    ]


def sync_full_database(model, model_path: str, data_path: str) -> dict:
    """Eksportdan oldin barcha jadvallarni yangilaydi."""
    save_runtime_paths(model_path, data_path)
    sync_affix_stats(data_path)
    snap = sync_model_metrics(model, model_path, data_path)
    return build_manifest(snap)


def build_manifest(snap: ModelMetricsSnapshot | None = None) -> dict:
    state = RuntimeState.get_singleton()
    return {
        "exported_at": timezone.now().isoformat(timespec="seconds"),
        "active_model_path": state.active_model_path,
        "active_data_path": state.active_data_path,
        "tables": {
            "activity_log": ActivityLog.objects.count(),
            "contact_messages": ContactMessage.objects.count(),
            "model_metrics": ModelMetricsSnapshot.objects.count(),
            "affix_categories": AffixCategoryStat.objects.count(),
            "affix_details": AffixDetail.objects.count(),
            "training_records": TrainingRecord.objects.count(),
            "generated_exports": GeneratedExport.objects.count(),
        },
        "active_metrics": {
            "word_accuracy": snap.word_accuracy if snap else None,
            "state_accuracy": snap.state_accuracy if snap else None,
            "boundary_f1": snap.boundary_f1 if snap else None,
            "total_words": snap.total_words if snap else None,
            "fsm_states": snap.fsm_states if snap else None,
        } if snap else {},
    }


def export_database_zip(model, model_path: str, data_path: str) -> tuple[bytes, str]:
    """SQLite + manifest + oxirgi model/dataset fayllarini ZIP qilib qaytaradi."""
    manifest = sync_full_database(model, model_path, data_path)
    buf = BytesIO()
    db_path = Path(settings.DATABASES["default"]["NAME"])
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_name = f"uzbekmorph_backup_{ts}.zip"

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if db_path.exists():
            zf.write(db_path, arcname="uzbekmorph.db")
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

        mp = Path(model_path)
        if mp.exists():
            zf.write(mp, arcname=f"artifacts/model/{mp.name}")

        dp = Path(data_path)
        if dp.exists():
            zf.write(dp, arcname=f"artifacts/dataset/{dp.name}")

        readme = (
            "UzbekMorph ma'lumotlar bazasi eksporti\n"
            "=====================================\n\n"
            "uzbekmorph.db — SQLite3 jadvallar:\n"
            "  • web_runtimestate — faol model/dataset yo'llari\n"
            "  • web_activitylog — kunlik faollik\n"
            "  • web_contactmessage — aloqa xabarlari\n"
            "  • web_modelmetricssnapshot — model samaradorligi\n"
            "  • web_affixcategorystat — affiks kategoriyalari\n"
            "  • web_affixdetail — suffix/prefiks batafsil statistika\n"
            "  • web_trainingrecord — o'rgatish tarixi\n"
            "  • web_generatedexport — batch eksportlar\n\n"
            "artifacts/ — eng oxirgi model JSON va dataset CSV\n"
        )
        zf.writestr("README.txt", readme)

    buf.seek(0)
    return buf.read(), zip_name
