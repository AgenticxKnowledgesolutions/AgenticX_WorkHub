import os

from django.conf import settings
from rest_framework import serializers

from .models import DocumentCategory, DocumentFile

ALLOWED_EXT = {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.jpg', '.jpeg', '.png', '.txt', '.csv'}
CONTENT_TYPES = {
    '.pdf': 'application/pdf', '.doc': 'application/msword',
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.xls': 'application/vnd.ms-excel', '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    '.ppt': 'application/vnd.ms-powerpoint',
    '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.txt': 'text/plain', '.csv': 'text/csv',
}


def real_type_matches(ext, head):
    """Check the file's first bytes, so a renamed file (e.g. a program called .pdf) is refused."""
    if ext == '.pdf':
        return head.startswith(b'%PDF')
    if ext in ('.docx', '.xlsx', '.pptx'):
        return head.startswith(b'PK\x03\x04')                       # Office Open XML = zip
    if ext in ('.doc', '.xls', '.ppt'):
        return head.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1')   # old Office format
    if ext in ('.jpg', '.jpeg'):
        return head.startswith(b'\xff\xd8\xff')
    if ext == '.png':
        return head.startswith(b'\x89PNG\r\n\x1a\n')
    if ext in ('.txt', '.csv'):
        if b'\x00' in head:
            return False
        try:
            head.decode('utf-8')
        except UnicodeDecodeError:
            try:
                head[:-3].decode('utf-8')                            # last character may be cut in half
            except UnicodeDecodeError:
                return False
        return True
    return False


class DocumentCategorySerializer(serializers.ModelSerializer):
    file_count = serializers.SerializerMethodField()
    code = serializers.CharField(max_length=30, required=False, allow_blank=True)

    class Meta:
        model = DocumentCategory
        fields = '__all__'

    def get_file_count(self, obj):
        return obj.documents.filter(is_archived=False).count()

    def validate_name(self, v):
        v = ' '.join((v or '').split())
        if not v:
            raise serializers.ValidationError('Please enter a category name.')
        qs = DocumentCategory.objects.filter(name__iexact=v)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('This category already exists.')
        return v

    def create(self, data):
        if not data.get('code'):
            import re
            base = 'CAT-' + re.sub(r'[^A-Z0-9]+', '-', data['name'].upper()).strip('-')[:20]
            code, n = base, 2
            while DocumentCategory.objects.filter(code=code).exists():
                code, n = f'{base[:24]}-{n}', n + 1
            data['code'] = code
        return super().create(data)


class DocumentFileSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    owner_name = serializers.CharField(source='owner_employee.full_name', read_only=True)
    owner_code = serializers.CharField(source='owner_employee.employee_id', read_only=True)
    access_label = serializers.CharField(source='get_access_role_display', read_only=True)
    doc_type_label = serializers.CharField(source='get_doc_type_display', read_only=True)
    uploaded_by_name = serializers.SerializerMethodField()
    upload = serializers.FileField(write_only=True, required=False)

    class Meta:
        model = DocumentFile
        exclude = ['file']  # the stored file path is never sent to the browser
        read_only_fields = ['original_name', 'content_type', 'file_size', 'is_archived', 'archived_at',
                            'archived_by', 'uploaded_by', 'created_at', 'updated_at']

    def get_uploaded_by_name(self, obj):
        u = obj.uploaded_by
        if not u:
            return ''
        emp = getattr(u, 'employee', None)
        return emp.full_name if emp else (u.get_full_name() or u.email)

    def validate_title(self, v):
        v = ' '.join((v or '').split())
        if not v:
            raise serializers.ValidationError('Please enter a title.')
        return v

    def validate_upload(self, f):
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in ALLOWED_EXT:
            raise serializers.ValidationError('Allowed files: PDF, Word, Excel, PowerPoint, JPG, PNG, TXT, CSV.')
        if f.size > settings.DOCUMENT_MAX_BYTES:
            raise serializers.ValidationError('The file is larger than 10 MB.')
        if f.size == 0:
            raise serializers.ValidationError('The file is empty.')
        head = f.read(2048)
        f.seek(0)
        if not real_type_matches(ext, head):
            raise serializers.ValidationError(f'This file is not a real {ext[1:].upper()} file.')
        return f

    def validate(self, attrs):
        kind = attrs.get('kind', getattr(self.instance, 'kind', 'COMPANY'))
        if not self.instance and not attrs.get('upload'):
            raise serializers.ValidationError({'upload': 'Please choose a file.'})
        if kind == 'COMPANY' and not attrs.get('category', getattr(self.instance, 'category', None)):
            raise serializers.ValidationError({'category': 'Please choose a category.'})
        if kind == 'EMPLOYEE' and not attrs.get('doc_type', getattr(self.instance, 'doc_type', '')):
            attrs['doc_type'] = 'OTHER'
        return attrs
