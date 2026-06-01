# UzbekMorph — O'zbek tili matn tahlil platformasi

Django asosidagi web sayt: ochiq foydalanuvchi interfeysi, admin panel, Tensor FSM morfologik tahlil.

## Loyiha tuzilmasi

```
├── manage.py
├── config/              # Django sozlamalari
├── data/                # Dataset va runtime ma'lumotlar
│   └── admin_all_final.csv
└── web/                 # Asosiy ilova (hammasi shu yerda)
    ├── views.py         # Sahifalar va API
    ├── urls.py
    ├── models.py        # SQLite jadvallar
    ├── db_service.py
    ├── preprocess.py    # Matn va morfologiya yordamchi funksiyalar
    ├── ml/              # Tensor FSM modeli
    │   ├── tensor_fsm.py
    │   ├── train.py
    │   ├── predict.py
    │   └── model_admin_v2.json
    ├── templates/web/   # HTML shablonlar
    ├── static/          # CSS, JS, rasmlar
    └── migrations/
```

## O'rnatish

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Brauzer: http://127.0.0.1:8000/

Admin panel: http://127.0.0.1:8000/admin/

## Production

`.env.example` ni `.env` ga nusxalang:

- `DJANGO_DEBUG=False`
- `DJANGO_SECRET_KEY`
- `DJANGO_ALLOWED_HOSTS`
- `ADMIN_PASSWORD`

```bash
python manage.py collectstatic --noinput
```

## Model o'rgatish (CLI)

```bash
python web/ml/train.py --data data/admin_all_final.csv --out web/ml/model_admin_v2.json
python web/ml/predict.py --model web/ml/model_admin_v2.json --word kitoblarimdan
```
