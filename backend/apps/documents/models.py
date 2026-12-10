import os
import uuid

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models

# Files live in a private folder (backend/private_files), never served as public URLs.
# They are only sent through the permission-checked download endpoint.
class PrivateStorage(FileSystemStorage):
    """Reads the folder from settings each time (works on any computer/server, and in tests)."""

    @property
    def base_location(self):
        return str(settings.PRIVATE_FILES_ROOT)

    @property
    def location(self):
        return os.path.abspath(self.base_location)


def get_private_storage():
    # A function (not a fixed path) so database migrations don't contain this computer's folder path.
    # Hosted on Render (10 Dec 2026): a private Supabase Storage bucket (settings.DOCUMENT_S3).
    if getattr(settings, 'DOCUMENT_S3', None):
        from storages.backends.s3 import S3Storage
        return S3Storage(**settings.DOCUMENT_S3)
    return PrivateStorage()


def private_upload_to(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f'documents/{uuid.uuid4().hex}{ext}'  # random name; the original name is kept in the database


class DocumentCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=30, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        verbose_name_plural = 'document categories'

    def __str__(self):
        return self.name


class DocumentFile(models.Model):
    KIND_CHOICES = [
        ('COMPANY', 'Company document'),
        ('EMPLOYEE', 'Employee document'),
    ]
    # Who can see a company document (employee documents: only that employee, Director and Admin).
    ACCESS_ROLES = [
        ('ALL', 'Everyone'),
        ('TRAINER', 'Trainers, Managers, Director, Admin'),
        ('MANAGEMENT', 'Managers, Director, Admin'),
        ('ADMIN', 'Director and Admin only'),
    ]
    EMPLOYEE_DOC_TYPES = [
        ('CERTIFICATE', 'Certificate'),
        ('ID_PROOF', 'ID proof'),
        ('EDUCATION', 'Degree / education'),
        ('EXPERIENCE', 'Experience certificate'),
        ('OFFER_LETTER', 'Offer / appointment letter'),
        ('OTHER', 'Other'),
    ]

    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='COMPANY')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.ForeignKey(DocumentCategory, on_delete=models.PROTECT, related_name='documents', null=True, blank=True)
    access_role = models.CharField(max_length=20, choices=ACCESS_ROLES, default='ALL')
    owner_employee = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, null=True, blank=True,
                                       related_name='documents', help_text='For employee documents')
    doc_type = models.CharField(max_length=20, choices=EMPLOYEE_DOC_TYPES, blank=True)

    file = models.FileField(storage=get_private_storage, upload_to=private_upload_to, null=True, blank=True)
    original_name = models.CharField(max_length=255, blank=True)
    content_type = models.CharField(max_length=100, blank=True)
    file_size = models.PositiveIntegerField(default=0, help_text='Bytes')

    is_archived = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        if self.kind == 'EMPLOYEE' and self.owner_employee_id:
            return f'{self.title} ({self.owner_employee.full_name})'
        return self.title
