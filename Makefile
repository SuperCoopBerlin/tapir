lint:
	poetry run black .

check-formatting:
	poetry run black --check .

test:
	SECRET_KEY='test-only' poetry run python manage.py collectstatic
	poetry run pytest --cov-report xml:coverage.xml --cov=tapir --cov-config=pyproject.toml

check-translations:
	cp tapir/translations/locale/de/LC_MESSAGES/django.po tapir/translations/locale/de/LC_MESSAGES/django-old.po
	cd tapir && SECRET_KEY='test-only' poetry run python ../manage.py makemessages --no-wrap -l de
	git diff --ignore-matching-lines=POT-Creation-Date --exit-code --no-index tapir/translations/locale/de/LC_MESSAGES/django.po tapir/translations/locale/de/LC_MESSAGES/django-old.po
	rm tapir/translations/locale/de/LC_MESSAGES/django-old.po

check-migrations:
	SECRET_KEY='test-only' poetry run python manage.py makemigrations --check
