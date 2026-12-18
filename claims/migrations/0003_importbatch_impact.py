from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("claims", "0002_import_batch")]

    operations = [
        migrations.AddField(
            model_name="importbatch",
            name="impact",
            field=models.JSONField(editable=False, null=True),
        ),
    ]
