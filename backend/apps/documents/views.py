import os

from django.db.models import Q
from django.http import FileResponse
from django.utils import timezone
from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError, NotFound
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from apps.accounts.permissions import get_employee, hide_admin_attendance
from apps.audit.recorder import log_event
from apps.employees.models import Employee
from .models import DocumentCategory, DocumentFile
from .images import shrink_image
from .serializers import DocumentCategorySerializer, DocumentFileSerializer, CONTENT_TYPES

# Documents (requirement 4.12; owner decisions 26 Nov 2026):
# - COMPANY documents: Director and Admin upload, edit and archive. Visible by access level:
#     Everyone / Trainers+ / Managers+ / Director & Admin only.
# - EMPLOYEE documents (certificates, ID proofs): the employee uploads their own; the Director can upload
#   for anyone. Visible only to that employee, the Director and the Admin.
# - Files are private (random names, outside the web folder). Download goes through a permission check
#   and every download is written to the audit log. Nothing is deleted: documents are archived.

ACCESS_FOR_ROLE = {
    'manager': ['ALL', 'TRAINER', 'MANAGEMENT'],
    'trainer': ['ALL', 'TRAINER'],
}


def sees_all(user):
    return user.is_superuser or user.role in ('director', 'admin')


def is_director(user):
    return user.is_superuser or user.role == 'director'


class CategoryPermission(permissions.BasePermission):
    message = 'Only the Director and Admin can manage document categories.'

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        return request.method in permissions.SAFE_METHODS or sees_all(request.user)


class DocumentCategoryViewSet(viewsets.ModelViewSet):
    queryset = DocumentCategory.objects.all().order_by('name')
    serializer_class = DocumentCategorySerializer
    permission_classes = [CategoryPermission]
    http_method_names = ['get', 'post', 'put', 'patch', 'head', 'options']


class DocumentPagination(PageNumberPagination):
    """The Employee Documents folders load every file at once (?page_size=, max 5000)."""
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 5000


class DocumentFileViewSet(viewsets.ModelViewSet):
    serializer_class = DocumentFileSerializer
    pagination_class = DocumentPagination
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']  # delete = permanent (owner, 9 Dec 2026)

    def visible(self):
        """Every document this person may see (archived ones only for Director/Admin)."""
        user = self.request.user
        qs = DocumentFile.objects.select_related('category', 'owner_employee', 'uploaded_by', 'uploaded_by__employee')
        if sees_all(user):
            # Owner, 9 Dec 2026: the Director doesn't see the Admin's employee documents.
            return hide_admin_attendance(user, qs, path='owner_employee')
        me = get_employee(user)
        company = Q(kind='COMPANY', access_role__in=ACCESS_FOR_ROLE.get(user.role, ['ALL']))
        own = Q(kind='EMPLOYEE', owner_employee=me) if me else Q(pk__in=[])
        return qs.filter(company | own).filter(is_archived=False)

    def get_queryset(self):
        qs = self.visible()
        p = self.request.query_params
        if p.get('kind'):
            qs = qs.filter(kind=p['kind'])
        if p.get('category'):
            qs = qs.filter(category_id=p['category'])
        if p.get('owner'):
            qs = qs.filter(owner_employee_id=p['owner'])
        if self.action == 'list' and p.get('archived') != '1':
            qs = qs.filter(is_archived=False)
        if p.get('search'):
            q = p['search']
            qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q) | Q(original_name__icontains=q)
                           | Q(owner_employee__full_name__icontains=q))
        return qs

    # ---------- upload ----------
    def perform_create(self, serializer):
        user = self.request.user
        data = serializer.validated_data
        kind = data.get('kind', 'COMPANY')
        upload = data.pop('upload')
        extra = {}
        if kind == 'COMPANY':
            if not sees_all(user):
                raise PermissionDenied('Only the Director and Admin can upload company documents.')
            extra['owner_employee'] = None
            extra['doc_type'] = ''
        else:
            me = get_employee(user)
            owner = data.get('owner_employee')
            if is_director(user):
                owner = owner or me
                if owner is None:
                    raise ValidationError({'owner_employee': 'Choose the employee this document belongs to.'})
                if owner.user_id and owner.user.role == 'admin':
                    raise PermissionDenied("The Admin keeps their own documents.")
            elif user.role == 'admin' and owner and owner.user_id and owner.user.role == 'director':
                pass  # the Admin adds the Director (9 Dec 2026), incl. their degree/experience files
            else:
                if me is None:
                    raise ValidationError({'detail': 'Your login is not linked to an employee profile.'})
                if owner and owner.pk != me.pk:
                    raise PermissionDenied('You can only upload your own documents.')
                owner = me
            extra.update(owner_employee=owner, access_role='ADMIN', category=None)
        ext = os.path.splitext(upload.name)[1].lower()
        upload = shrink_image(upload)    # big photos made smaller (storage space when hosted)
        serializer.save(file=upload, original_name=os.path.basename(upload.name)[:255],
                        content_type=CONTENT_TYPES.get(ext, 'application/octet-stream'),
                        file_size=upload.size, uploaded_by=user, **extra)

    # ---------- edit details (not the file) ----------
    def perform_update(self, serializer):
        doc = serializer.instance
        user = self.request.user
        if doc.kind == 'COMPANY' and not sees_all(user):
            raise PermissionDenied('Only the Director and Admin can edit company documents.')
        if doc.kind == 'EMPLOYEE' and not (is_director(user) or (get_employee(user) and doc.owner_employee_id == get_employee(user).id)):
            raise PermissionDenied('You cannot edit this document.')
        serializer.validated_data.pop('upload', None)
        serializer.validated_data.pop('kind', None)
        serializer.validated_data.pop('owner_employee', None)
        serializer.save()

    def _can_archive(self, user, doc):
        if doc.kind == 'COMPANY':
            return sees_all(user)
        me = get_employee(user)
        return is_director(user) or (me is not None and doc.owner_employee_id == me.id)

    def perform_destroy(self, doc):
        """Permanent delete (owner, 9 Dec 2026): who may archive may delete; the Admin may delete anything they see.
        The stored file is removed too. The audit signal records the deletion."""
        user = self.request.user
        if not (self._can_archive(user, doc) or user.role == 'admin'):
            raise PermissionDenied('You cannot delete this document.')
        f = doc.file
        name = f.name if f else ''
        storage = f.storage if f else None
        doc.delete()
        if name and storage is not None:
            try:
                storage.delete(name)
            except OSError:
                pass

    @action(detail=True, methods=['post'], url_path='archive')
    def archive(self, request, pk=None):
        doc = self.get_object()
        if not self._can_archive(request.user, doc):
            raise PermissionDenied('You cannot archive this document.')
        archive = request.data.get('archive', True) not in (False, 'false', '0', 0)
        if archive and not doc.is_archived:
            doc.is_archived, doc.archived_at, doc.archived_by = True, timezone.now(), request.user
        elif not archive and doc.is_archived:
            if not sees_all(request.user):
                raise PermissionDenied('Only the Director and Admin can restore archived documents.')
            doc.is_archived, doc.archived_at, doc.archived_by = False, None, None
        doc.save()
        return Response(DocumentFileSerializer(doc, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['get'], url_path='download')
    def download(self, request, pk=None):
        doc = self.get_object()  # only documents this person may see
        if not doc.file:
            raise NotFound('This document has no file.')
        try:
            fh = doc.file.open('rb')
        except Exception:   # missing on this computer's disk or in the online storage
            raise NotFound('The file is missing from storage. Please contact the Director.')
        log_event('Document downloaded', 'Documents', doc.pk, str(doc), request=request,
                  details=f'{doc.get_kind_display()}: {doc.original_name}')
        return FileResponse(fh, as_attachment=True, filename=doc.original_name or f'document-{doc.pk}',
                            content_type=doc.content_type or 'application/octet-stream')

    @action(detail=False, methods=['get'], url_path='employees')
    def employee_choices(self, request):
        """Director/Admin: employees to pick when uploading or filtering employee documents."""
        if not sees_all(request.user):
            raise PermissionDenied('Not allowed.')
        rows = hide_admin_attendance(request.user, Employee.objects.select_related('department', 'designation'),
                                     path='').order_by('full_name')
        return Response([{
            'id': e.id, 'full_name': e.full_name, 'employee_id': e.employee_id,
            'employment_status': e.employment_status,
            'department_name': e.department.name if e.department_id else '',
            'designation_title': e.designation.title if e.designation_id else '',
        } for e in rows])
