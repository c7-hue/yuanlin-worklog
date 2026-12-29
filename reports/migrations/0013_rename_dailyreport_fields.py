from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("reports", "0012_employeeinvitation")]
    operations = [
        migrations.RenameField(
            model_name="dailyreport", old_name="today_work", new_name="planned_work"
        ),
        migrations.RenameField(
            model_name="dailyreport", old_name="blockers", new_name="difficulty"
        ),
    ]

