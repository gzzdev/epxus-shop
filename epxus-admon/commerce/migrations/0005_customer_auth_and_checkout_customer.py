from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("commerce", "0004_checkoutidempotencykey")]

    operations = [
        migrations.AddField(
            model_name="customer",
            name="password_hash",
            field=models.CharField(default="!", max_length=255),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="customer",
            name="updated_at",
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.AddField(
            model_name="tenantcheckout",
            name="customer",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="checkouts",
                to="commerce.customer",
            ),
        ),
    ]
