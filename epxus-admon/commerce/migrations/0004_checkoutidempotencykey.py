from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("commerce", "0003_tenantcheckout_order")]

    operations = [
        migrations.CreateModel(
            name="CheckoutIdempotencyKey",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(max_length=255)),
                ("operation", models.CharField(max_length=80)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("checkout", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="idempotency_keys", to="commerce.tenantcheckout")),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="checkout_idempotency_keys", to="commerce.tenant")),
            ],
            options={
                "constraints": [models.UniqueConstraint(fields=("tenant", "key", "operation"), name="unique_checkout_idempotency_key")],
            },
        ),
    ]
