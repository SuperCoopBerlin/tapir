from django.db import migrations


def delete_open_door_feature_flag(apps, schema_editor):
    apps.get_model("core", "FeatureFlag").objects.filter(
        flag_name="feature_flags.accounts.open_door"
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_rename_empty_feature_flag"),
    ]

    operations = [
        migrations.RunPython(delete_open_door_feature_flag, migrations.RunPython.noop),
    ]
