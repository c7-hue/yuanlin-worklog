from django.db import migrations


def setup_reporting_group(apps, schema_editor):
    apps.get_model('auth', 'Group').objects.using(schema_editor.connection.alias).get_or_create(
        name='汇报管理员'
    )


class Migration(migrations.Migration):
    dependencies = [
        ('reports', '0004_weekly_workspace'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]
    operations = [migrations.RunPython(setup_reporting_group, migrations.RunPython.noop)]
