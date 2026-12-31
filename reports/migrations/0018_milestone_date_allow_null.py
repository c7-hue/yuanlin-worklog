# Generated manually for the merge of developer-mm: the Milestone model allows
# a null date (unscheduled tasks) but 0014/0016 created the column NOT NULL.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("reports", "0017_milestone_categories"),
    ]

    operations = [
        migrations.AlterField(
            model_name="milestone",
            name="date",
            field=models.DateField(blank=True, null=True, verbose_name="截止日期"),
        ),
    ]
