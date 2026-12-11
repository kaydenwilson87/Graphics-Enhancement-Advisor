from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("advisor", "0005_compatibility_is_rejected"),
    ]

    operations = [
        migrations.AddField(
            model_name="gpu",
            name="performance_tier",
            field=models.CharField(
                blank=True,
                choices=[("entry", "Entry-level"), ("mid", "Mid-range"), ("high", "High-end"), ("enthusiast", "Enthusiast")],
                default="",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="gpu",
            name="vram_gb",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
    ]
