from django.db import migrations, models


def create_email_templates(apps, schema_editor):
    EmailTemplate = apps.get_model("api", "EmailTemplate")
    for key in (
        "client_inquiry_receipt",
        "client_status_update",
        "owner_inquiry_alert",
    ):
        EmailTemplate.objects.using(schema_editor.connection.alias).get_or_create(key=key)


def remove_email_templates(apps, schema_editor):
    EmailTemplate = apps.get_model("api", "EmailTemplate")
    EmailTemplate.objects.using(schema_editor.connection.alias).filter(
        key__in=(
            "client_inquiry_receipt",
            "client_status_update",
            "owner_inquiry_alert",
        )
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0004_alter_contactinquiry_status_emailnotification"),
    ]

    operations = [
        migrations.CreateModel(
            name="EmailTemplate",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "key",
                    models.CharField(
                        choices=[
                            ("client_inquiry_receipt", "Client inquiry receipt"),
                            ("client_status_update", "Client status update"),
                            ("owner_inquiry_alert", "Owner inquiry alert"),
                        ],
                        max_length=50,
                        unique=True,
                    ),
                ),
                (
                    "html_content",
                    models.TextField(
                        blank=True,
                        help_text=(
                            "Paste your complete HTML with embedded <style> and <script> blocks. "
                            "Email clients generally block JavaScript, so scripts will not run in "
                            "the received email. Django template variables and tags are supported. "
                            "Leave blank to use the bundled template."
                        ),
                        verbose_name="HTML, CSS & JavaScript",
                    ),
                ),
                (
                    "text_content",
                    models.TextField(
                        blank=True,
                        help_text="Plain-text Django template. Leave blank to use the bundled template.",
                    ),
                ),
            ],
        ),
        migrations.RunPython(create_email_templates, remove_email_templates),
    ]
