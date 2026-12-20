from django.db import models

# Create your models here.


class Project(models.Model):
    title = models.CharField(max_length=150)
    slug = models.SlugField(unique=True)
    summary = models.TextField()
    tech_stack = models.CharField(max_length=255)
    live_url = models.URLField(blank=True)
    repo_url = models.URLField(blank=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title

class Note(models.Model):
    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    excerpt = models.TextField()
    content = models.TextField()
    tag = models.CharField(max_length=50, default='Engineering')
    published_at = models.DateField(auto_now_add=True)

    def __str__(self):
        return self.title

class ContactInquiry(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("confirmed", "Confirmed"),
        ("quoted", "Quoted"),
    ]
    name = models.CharField(max_length=120)
    email = models.EmailField()
    project_type = models.CharField(max_length=120, blank=True)
    timeline = models.CharField(max_length=120, blank=True)
    budget = models.CharField(max_length=80, blank=True)
    booking_slot = models.CharField(max_length=120, blank=True)
    message = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    quoted_budget = models.CharField(max_length=80, blank=True)
    meeting_link = models.URLField(blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.email})"


class EmailNotification(models.Model):
    class State(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    inquiry = models.ForeignKey(
        ContactInquiry,
        on_delete=models.CASCADE,
        related_name="email_notifications",
    )
    idempotency_key = models.CharField(max_length=180, unique=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.PENDING)
    last_error = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.idempotency_key} ({self.state})"