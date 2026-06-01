from django.urls import path
from . import views

urlpatterns = [
    # ── Umumiy ────────────────────────────────────────────────────────────
    path("", views.index, name="index"),                    # → /dashboard/
    path("imkoniyatlar/", views.imkoniyatlar_page, name="imkoniyatlar"),
    path("imkoniyatlar/<slug>/", views.capability_page, name="capability_detail"),
    path("biz-haqimizda/", views.about_page, name="about"),
    path("aloqa/", views.contact_page, name="contact"),
    path("dashboard/", views.dashboard_redirect, name="dashboard"),

    # ── Admin auth ─────────────────────────────────────────────────────────
    path("admin/", views.admin_login_view, name="admin_login"),
    path("admin-login/", views.admin_login_view, name="admin_login_post"),
    path("admin-logout/", views.admin_logout_view, name="admin_logout"),

    # ── Admin sahifalar (login talab qilinadi) ─────────────────────────────
    path("admin/dashboard/", views.admin_home,           name="admin_home"),
    path("admin/analyze/",   views.admin_analyze_page,  name="admin_analyze"),
    path("admin/compare/",   views.admin_compare_page,  name="admin_compare"),
    path("admin/evaluate/",  views.admin_evaluate_page, name="admin_evaluate"),
    path("admin/train/",     views.admin_train_page,    name="admin_train"),
    path("admin/batch/",     views.admin_batch_page,    name="admin_batch"),
    path("admin/model-info/", views.admin_model_info_page, name="admin_model_info"),
    path("admin/model/download/", views.admin_model_download, name="admin_model_download"),
    path("admin/dataset/download/", views.admin_dataset_download, name="admin_dataset_download"),
    path("admin/database/download/", views.admin_database_download, name="admin_database_download"),
    path("admin/affixes/",   views.admin_affixes_page,  name="admin_affixes"),
    path("admin/activity/",  views.admin_activity_page, name="admin_activity"),

    # ── API endpoints ──────────────────────────────────────────────────────
    path("api/analyze/",             views.analyze,                  name="api_analyze"),
    path("api/text-analyze/",        views.text_analyze,             name="api_text_analyze"),
    path("api/compare/",             views.compare,                  name="api_compare"),
    path("api/activity-data/",       views.activity_data,            name="api_activity_data"),
    path("api/affix-stats/",         views.affix_stats,              name="api_affix_stats"),
    path("api/evaluate/",            views.evaluate,                 name="api_evaluate"),
    path("api/train/",               views.train_view,               name="api_train"),
    path("api/batch/segment/",       views.batch_segment_tokens,     name="batch_segment_tokens"),
    path("api/upload/dataset/",      views.upload_dataset,           name="upload_dataset"),
    path("api/upload/dataset/resolve/", views.resolve_uploaded_dataset, name="resolve_uploaded_dataset"),
    path("api/upload/model/",        views.upload_model,             name="upload_model"),
    path("api/load-model/",          views.load_model_file,          name="load_model"),
    path("api/batch/download/",      views.batch_download,           name="batch_download"),
    path("api/contact/",             views.contact_submit,           name="contact_submit"),
    path("api/prepare/download/",    views.prepare_download,         name="prepare_download"),
]
