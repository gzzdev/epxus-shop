from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("commerce", "0002_tenantcheckout")]

    operations = [
        migrations.AddField(
            model_name="tenantcheckout",
            name="saleor_order_id",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="tenantcheckout",
            name="status",
            field=models.CharField(default="OPEN", max_length=40),
        ),
    ]
