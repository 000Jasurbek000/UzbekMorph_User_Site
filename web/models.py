"""UzbekMorph SQLite modellari — faollik, affikslar, model ko'rsatkichlari."""
from django.db import models


class RuntimeState(models.Model):
    """Faol model va dataset yo'llari (bitta qator)."""
    active_model_path = models.CharField(max_length=500, default="")
    active_data_path = models.CharField(max_length=500, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Runtime holat"

    @classmethod
    def get_singleton(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class ActivityLog(models.Model):
    """Kunlik API faolligi."""
    date = models.DateField(unique=True, db_index=True)
    total = models.PositiveIntegerField(default=0)
    analyze = models.PositiveIntegerField(default=0)
    compare = models.PositiveIntegerField(default=0)
    batch = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-date"]
        verbose_name = "Faollik jurnali"


class ContactMessage(models.Model):
    """Aloqa formasi xabarlari."""
    name = models.CharField(max_length=200)
    email = models.EmailField()
    subject = models.CharField(max_length=300, default="Umumiy savol")
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class ModelMetricsSnapshot(models.Model):
    """Model baholash natijalari (faol snapshot)."""
    model_path = models.CharField(max_length=500)
    dataset_path = models.CharField(max_length=500)
    model_name = models.CharField(max_length=255, blank=True)
    dataset_name = models.CharField(max_length=255, blank=True)
    total_words = models.PositiveIntegerField(default=0)
    word_accuracy = models.FloatField(default=0)
    state_accuracy = models.FloatField(default=0)
    boundary_f1 = models.FloatField(default=0)
    boundary_precision = models.FloatField(default=0)
    boundary_recall = models.FloatField(default=0)
    average_confidence = models.FloatField(default=0)
    fsm_states = models.PositiveSmallIntegerField(default=0)
    alphabet_size = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class AffixCategoryStat(models.Model):
    """Affiks kategoriyasi bo'yicha statistika (dataset asosida)."""
    dataset_path = models.CharField(max_length=500, db_index=True)
    category_key = models.CharField(max_length=50)
    label = models.CharField(max_length=100)
    count = models.PositiveIntegerField(default=0)
    pct = models.FloatField(default=0)
    color = models.CharField(max_length=20, default="#64748b")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ["dataset_path", "category_key"]
        ordering = ["-count"]


class AffixDetail(models.Model):
    """Aniq affiks/suffix yozuvlari (tags/subtypes bo'yicha)."""
    dataset_path = models.CharField(max_length=500, db_index=True)
    affix_text = models.CharField(max_length=120)
    tag = models.CharField(max_length=50)
    subtype = models.CharField(max_length=50, blank=True)
    category = models.CharField(max_length=50)
    count = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ["dataset_path", "affix_text", "tag", "subtype"]
        ordering = ["-count"]


class TrainingRecord(models.Model):
    """Model o'rgatish tarixi."""
    model_path = models.CharField(max_length=500)
    dataset_path = models.CharField(max_length=500)
    train_mode = models.CharField(max_length=20, default="replace")
    alpha = models.FloatField(default=0.1)
    sample_count = models.PositiveIntegerField(default=0)
    fallback_rows = models.PositiveIntegerField(default=0)
    word_accuracy = models.FloatField(null=True, blank=True)
    state_accuracy = models.FloatField(null=True, blank=True)
    boundary_f1 = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class GeneratedExport(models.Model):
    """Batch segmentatsiya eksportlari."""
    export_id = models.CharField(max_length=64, unique=True, db_index=True)
    file_path = models.CharField(max_length=500)
    original_name = models.CharField(max_length=255, blank=True)
    total_tokens = models.PositiveIntegerField(default=0)
    keep_tokens = models.PositiveIntegerField(default=0)
    delete_tokens = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
