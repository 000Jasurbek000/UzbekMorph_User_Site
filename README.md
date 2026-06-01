# UzbekMorph — O'zbek tili matn tahlil platformasi

Django asosidagi web sayt: ochiq foydalanuvchi interfeysi, admin panel, Tensor FSM morfologik tahlil.

## O'rnatish

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Brauzer: http://127.0.0.1:8000/

Admin panel: http://127.0.0.1:8000/admin/ (login: `.env.example` dagi `ADMIN_USERNAME` / `ADMIN_PASSWORD`)

## Production

`.env.example` ni `.env` ga nusxalang va quyidagilarni o'zgartiring:

- `DJANGO_DEBUG=False`
- `DJANGO_SECRET_KEY`
- `DJANGO_ALLOWED_HOSTS`
- `ADMIN_PASSWORD`

```bash
python manage.py collectstatic --noinput
```

## Tuzilma

- `config/` — Django sozlamalari
- `web/` — sahifalar, API, SQLite modellari
- `model/` — Tensor FSM modeli
- `static/` — CSS, JS, rasmlar
- `data/admin_all_final.csv` — o'quv dataseti
- `model/model_admin_v2.json` — tayyor model

## Imkoniyatlar

- Bosh sahifa va imkoniyatlar sahifalari
- Morfologik tahlil, taqqoslash, model baholash
- Admin: o'rgatish, batch segmentatsiya, affiks statistikasi
- SQLite3 ma'lumotlar bazasi va ZIP eksport
