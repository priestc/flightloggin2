from django.db import migrations


class Migration(migrations.Migration):
    """
    The pre-migrations schema has backup_email as varchar(75) (Django 1.5's
    EmailField length). The model and 0001_initial say 254, so widen the
    real column to match.
    """

    dependencies = [('profile', '0001_initial')]

    operations = [
        migrations.RunSQL(
            "ALTER TABLE profile_profile ALTER COLUMN backup_email TYPE varchar(254)",
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
