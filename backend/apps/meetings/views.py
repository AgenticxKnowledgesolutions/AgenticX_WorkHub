from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.accounts.permissions import get_employee
from apps.tasks.models import Task
from apps.tasks.views import next_task_code
from .models import Meeting, MeetingActionItem
from .serializers import MeetingSerializer, MeetingActionItemSerializer

# Meetings (requirement 4.11; owner decision 26 Nov 2026):
# - Only the Director creates/edits meetings, adds notes and action items, cancels meetings and
#   converts action items into tasks.
# - A meeting is visible to its organiser, its participants, the Director and the Admin.
# - The person an action item is assigned to can mark it done.
# - Cancel (with a reason) keeps the record; delete removes it for good (owner, 9 Dec 2026: Director or Admin).


def is_director(user):
    return user.is_superuser or user.role == 'director'


def sees_all(user):
    return user.is_superuser or user.role in ('director', 'admin')


def visible_meetings(user):
    qs = Meeting.objects.select_related('organizer').prefetch_related(
        'participants', 'action_items', 'action_items__assignee', 'action_items__converted_task')
    if sees_all(user):
        return qs
    me = get_employee(user)
    if me is None:
        return qs.none()
    return qs.filter(Q(organizer=me) | Q(participants=me)).distinct()


class DirectorWrites(permissions.BasePermission):
    message = 'Only the Director can create or change meetings.'

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in permissions.SAFE_METHODS or getattr(view, 'action', None) in getattr(view, 'open_actions', ()):
            return True
        if request.method == 'DELETE' and getattr(view, 'basename', '') == 'meetings':
            return is_director(request.user) or request.user.role == 'admin'
        return is_director(request.user)


class MeetingViewSet(viewsets.ModelViewSet):
    serializer_class = MeetingSerializer
    permission_classes = [DirectorWrites]
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        qs = visible_meetings(self.request.user)
        p = self.request.query_params
        now = timezone.now()
        if p.get('when') == 'upcoming':
            qs = qs.filter(is_cancelled=False, date_time__gte=now).order_by('date_time')
        elif p.get('when') == 'past':
            qs = qs.filter(is_cancelled=False, date_time__lt=now).order_by('-date_time')
        elif p.get('when') == 'cancelled':
            qs = qs.filter(is_cancelled=True).order_by('-date_time')
        return qs

    def perform_create(self, serializer):
        serializer.save(organizer=get_employee(self.request.user))

    def perform_update(self, serializer):
        if serializer.instance.is_cancelled:
            raise ValidationError({'detail': 'A cancelled meeting cannot be changed.'})
        serializer.save()

    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel(self, request, pk=None):
        m = self.get_object()
        reason = (request.data.get('reason') or '').strip()
        if not reason:
            raise ValidationError({'detail': 'Please give a reason for cancelling the meeting.'})
        if m.is_cancelled:
            raise ValidationError({'detail': 'This meeting is already cancelled.'})
        m.is_cancelled, m.cancel_reason = True, reason
        m.save()
        return Response(MeetingSerializer(m, context=self.get_serializer_context()).data)


class MeetingActionItemViewSet(viewsets.ModelViewSet):
    serializer_class = MeetingActionItemSerializer
    permission_classes = [DirectorWrites]
    open_actions = ('mark_done',)  # the assignee may tick their own action as done

    def get_queryset(self):
        meetings = visible_meetings(self.request.user).values('id')
        return MeetingActionItem.objects.select_related('meeting', 'assignee', 'converted_task').filter(meeting__in=meetings)

    def perform_create(self, serializer):
        meeting = serializer.validated_data['meeting']
        if not visible_meetings(self.request.user).filter(pk=meeting.pk).exists():
            raise PermissionDenied('Meeting not found.')
        if meeting.is_cancelled:
            raise ValidationError({'detail': 'This meeting is cancelled.'})
        serializer.save()

    def perform_destroy(self, instance):
        if instance.converted_task_id:
            raise ValidationError({'detail': 'This action is already a task and cannot be removed.'})
        instance.delete()

    @action(detail=True, methods=['post'], url_path='done')
    def mark_done(self, request, pk=None):
        item = self.get_object()
        me = get_employee(request.user)
        if not (is_director(request.user) or (me and item.assignee_id == me.id)):
            raise PermissionDenied('Only the person this action is assigned to (or the Director) can update it.')
        done = request.data.get('done', True) not in (False, 'false', '0', 0)
        item.is_completed = done
        item.completed_at = timezone.now() if done else None
        item.save()
        return Response(MeetingActionItemSerializer(item).data)

    @action(detail=True, methods=['post'], url_path='convert-to-task')
    def convert_to_task(self, request, pk=None):
        item = self.get_object()
        if item.converted_task_id:
            raise ValidationError({'detail': f'Already converted to task {item.converted_task.task_code}.'})
        if item.assignee.employment_status != 'ACTIVE':
            raise ValidationError({'detail': f'{item.assignee.full_name} is not active.'})
        from apps.tasks.views import assignee_problem
        problem = assignee_problem(request.user, [item.assignee], get_employee(request.user))
        if problem:
            raise ValidationError({'detail': problem + ' Keep it as a meeting action point instead.'})
        m = item.meeting
        with transaction.atomic():
            task = Task.objects.create(
                task_code=next_task_code(),
                title=item.description[:200],
                description=f"Action item from the meeting \"{m.title}\" on {timezone.localtime(m.date_time):%d %b %Y}.\n\n{item.description}",
                category='OPERATIONAL', priority='MEDIUM', status='ASSIGNED',
                due_date=item.due_date, created_by=get_employee(request.user) or m.organizer,
            )
            task.assignees.add(item.assignee)
            item.converted_task = task
            item.save()
        return Response({'detail': f'Task {task.task_code} created for {item.assignee.full_name}.',
                         'task_id': task.id, 'task_code': task.task_code,
                         'action_item': MeetingActionItemSerializer(item).data})
