from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("marketplace", "0001_initial")]
    operations = [
        migrations.RenameField("booking", "stripe_checkout_id", "payment_link_id"),
    ]
