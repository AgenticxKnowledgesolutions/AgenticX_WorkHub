from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import Task, TaskComment, TaskStatusHistory
from .serializers import TaskSerializer, TaskCommentSerializer
from apps.accounts.permissions import get_employee

# Task access rules (owner decision, 17 Nov 2026):
# - Director: sees all tasks; creates, assigns, edits, approves, sends back for rework, cancels any task.
# - Admin: sees all tasks, view only (can still work on tasks assigned to them).
# - Manager / Team Lead: sees tasks assigned to them + tasks they created; creates tasks and
#   manages (edit, approve, rework, cancel) the tasks they created.
# - Everyone else: sees only tasks assigned to them.
# - Assignees move their own task along: Acknowledge -> Start -> Submit for review.
# - Owner, 21 Dec 2026: a task you give yourself is either a PERSONAL TO-DO (only you see it; "Mark as done",
#   no review) or NEEDS REVIEW: the Director's own task is reviewed by the Admin, a Manager's by the Director.
#   Nobody approves or sends back their own work, or edits a task of theirs that is waiting for review.

OPEN_STATUSES = ('ASSIGNED', 'ACKNOWLEDGED', 'IN_PROGRESS', 'PENDING', 'SUBMITTED_FOR_REVIEW', 'REWORK_REQUIRED')


def sees_all_tasks(user):
    return user.is_superuser or user.role in ('director', 'admin')


def can_create_tasks(user):
    # Owner, 10 Dec 2026: the Admin also creates tasks, for the Director only.
    return user.is_superuser or user.role in ('director', 'manager', 'admin')


def _made_by_admin(task):
    c = task.created_by
    return bool(c and c.user_id and c.user.role == 'admin')


def can_manage_task(user, task):
    """Director manages every task except those the Admin gave; a Manager manages the tasks they
    created; the Admin manages the tasks they created (given to the Director)."""
    if task.is_personal:   # a personal to-do belongs only to the person who made it (21 Dec 2026)
        return task.created_by_id == getattr(get_employee(user), 'id', None)
    if user.is_superuser:
        return True
    if user.role == 'director':
        return not _made_by_admin(task)
    me = get_employee(user)
    if me is None or task.created_by_id != me.id:
        return False
    return user.role in ('manager', 'admin')


def _self_given(task):
    """The person who gave the task is also working on it."""
    return bool(task.created_by_id) and any(a.id == task.created_by_id for a in task.assignees.all())


def can_review_task(user, task):
    """Who may approve or send back for rework (owner, 21 Dec 2026)."""
    if task.is_personal or is_assignee(user, task):
        return False
    if _self_given(task):
        c = task.created_by
        giver = c.user.role if c and c.user_id else None
        if giver == 'director':
            return user.is_superuser or user.role == 'admin'      # the Director reports to the Admin
        if giver == 'manager':
            return user.is_superuser or user.role == 'director'
        return False
    return can_manage_task(user, task)


def _was_submitted(task):
    return task.status == 'SUBMITTED_FOR_REVIEW' or task.history.filter(new_status='SUBMITTED_FOR_REVIEW').exists()


def can_cancel_task(user, task):
    """Cancel (owner, 21 Dec 2026 gap fix): on your own "Needs review" task, only until you first submit it;
    after that only the reviewer (or whoever manages the task and is not working on it)."""
    if task.is_personal:
        return task.created_by_id == getattr(get_employee(user), 'id', None)
    if is_assignee(user, task):
        return can_manage_task(user, task) and not _was_submitted(task)
    return can_manage_task(user, task) or can_review_task(user, task)


def assignee_problem(user, people, me=None):
    """Who a task may be given to (owner "fix all logical gap", 21 Dec 2026). None = fine.
    - only active people;
    - nobody gives the Admin a task (the Admin keeps personal to-dos only);
    - the Admin gives tasks to the Director only (10 Dec 2026);
    - a Manager gives tasks to staff, not to the Director."""
    for a in people:
        if me is not None and a.id == me.id:
            continue
        role = a.user.role if a.user_id else ''
        if a.employment_status != 'ACTIVE':
            return f'{a.full_name} is not active, so a task cannot be given to them.'
        if role == 'admin':
            return 'Tasks cannot be given to the Admin.'
        if user.role == 'admin' and role != 'director':
            return 'The Admin gives tasks to the Director only.'
        if user.role == 'manager' and role == 'director':
            return 'A Manager cannot give tasks to the Director.'
    return None


def visible_tasks(user, qs):
    """Personal to-dos are seen only by the person who made them (owner, 21 Dec 2026)."""
    me = get_employee(user)
    return qs.filter(Q(is_personal=False) | Q(created_by=me)) if me else qs.filter(is_personal=False)


def can_delete_task(user, task):
    """Permanent delete (owner, 9 Dec 2026): whoever manages the task, plus the Admin. Your own personal
    to-do: always; your own "Needs review" task: only before you first submit it (21 Dec 2026)."""
    if task.is_personal:
        return task.created_by_id == getattr(get_employee(user), 'id', None)
    if is_assignee(user, task) and user.role != 'admin':
        return can_manage_task(user, task) and not _was_submitted(task)
    return can_manage_task(user, task) or user.role == 'admin'


def is_assignee(user, task):
    me = get_employee(user)
    return me is not None and any(a.id == me.id for a in task.assignees.all())


def next_task_code():
    last = Task.objects.filter(task_code__startswith='TSK-').order_by('-id').values_list('task_code', flat=True)
    n = 0
    for code in last[:50]:
        tail = code[4:]
        if tail.isdigit():
            n = max(n, int(tail))
    code = f'TSK-{n + 1:04d}'
    while Task.objects.filter(task_code=code).exists():
        n += 1
        code = f'TSK-{n + 1:04d}'
    return code


class TaskViewSet(viewsets.ModelViewSet):
    serializer_class = TaskSerializer
    permission_classes = [permissions.IsAuthenticated]
    # Cancel (with a reason) keeps the history; delete removes the task for good (owner, 9 Dec 2026).
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        qs = Task.objects.select_related('created_by', 'created_by__user').prefetch_related('assignees', 'comments', 'history').all()
        user = self.request.user
        qs = visible_tasks(user, qs)
        if not sees_all_tasks(user):
            me = get_employee(user)
            if me is None:
                return qs.none()
            qs = qs.filter(Q(assignees=me) | Q(created_by=me))

        status_param = self.request.query_params.get('status')
        priority_param = self.request.query_params.get('priority')
        assignee_param = self.request.query_params.get('assignee')

        if status_param:
            qs = qs.filter(status=status_param)
        if priority_param:
            qs = qs.filter(priority=priority_param)
        if assignee_param:
            qs = qs.filter(assignees__id=assignee_param)

        return qs.distinct()

    # ----- create / edit -----

    def perform_create(self, serializer):
        user = self.request.user
        me = get_employee(user)
        # Everyone may keep personal to-dos (owner, 21 Dec 2026); giving tasks to others stays as before.
        if not can_create_tasks(user) and not serializer.validated_data.get('is_personal'):
            raise PermissionDenied('Only the Director, the Admin or a Manager/Team Lead can create tasks.')
        if serializer.validated_data.get('is_personal'):
            # A personal to-do is only for yourself.
            if me is None or [a.id for a in serializer.validated_data.get('assignees') or []] not in ([], [me.id]):
                raise ValidationError({'detail': 'A personal to-do is only for yourself. Choose "Needs review" or another person.'})
            serializer.save(created_by=me, task_code=next_task_code(), status='ASSIGNED', assignees=[me])
            return
        if not serializer.validated_data.get('assignees'):
            raise ValidationError({'detail': 'Please choose at least one person to assign the task to.'})
        problem = assignee_problem(user, serializer.validated_data['assignees'], me)
        if problem:
            raise ValidationError({'detail': problem})
        serializer.save(created_by=get_employee(user), task_code=next_task_code(), status='ASSIGNED')

    def perform_destroy(self, task):
        if not can_delete_task(self.request.user, task):
            if is_assignee(self.request.user, task) and can_manage_task(self.request.user, task) and not task.is_personal:
                raise PermissionDenied('Your own task was already submitted for review, so it can no longer be deleted.')
            raise PermissionDenied('Only the Director, the Admin, or the Manager who created this task can delete it.')
        task.delete()   # comments and history go with it; the audit log records the deletion

    def perform_update(self, serializer):
        if not can_manage_task(self.request.user, serializer.instance):
            raise PermissionDenied('You cannot edit this task.')
        task = serializer.instance
        if task.status in ('COMPLETED', 'CANCELLED'):
            raise ValidationError({'detail': 'A completed or cancelled task cannot be edited.'})
        if task.status == 'SUBMITTED_FOR_REVIEW' and is_assignee(self.request.user, task):
            raise ValidationError({'detail': 'Your own task is waiting for review, so it cannot be edited now.'})
        if 'is_personal' in serializer.validated_data and serializer.validated_data['is_personal'] != task.is_personal:
            raise ValidationError({'detail': 'A task cannot be changed between personal to-do and shared task.'})
        if not task.is_personal and 'assignees' in serializer.validated_data:
            problem = assignee_problem(self.request.user, serializer.validated_data['assignees'], get_employee(self.request.user))
            if problem:
                raise ValidationError({'detail': problem})
        if task.is_personal and 'assignees' in serializer.validated_data and \
                [a.id for a in serializer.validated_data['assignees']] != [task.created_by_id]:
            raise ValidationError({'detail': 'A personal to-do is only for yourself.'})
        serializer.save()

    # ----- status changes -----

    def _transition(self, task, allowed_from, new_status, user, reason=''):
        if task.status not in allowed_from:
            raise ValidationError({'detail': f'This step is not allowed while the task is "{task.get_status_display()}".'})
        prev = task.status
        task.status = new_status
        if new_status == 'COMPLETED':
            task.completed_at = timezone.now()
        task.save()
        TaskStatusHistory.objects.create(
            task=task, previous_status=prev, new_status=new_status, changed_by=user, reason=reason,
        )

    def _require_assignee(self, request, task):
        if not is_assignee(request.user, task):
            raise PermissionDenied('Only the person this task is assigned to can do this.')

    def _require_reviewer(self, request, task):
        if task.is_personal:
            raise PermissionDenied('A personal to-do has no review. Use "Mark as done".')
        if is_assignee(request.user, task):
            raise PermissionDenied('You cannot approve or send back your own work.')
        if not can_review_task(request.user, task):
            if _self_given(task) and task.created_by and task.created_by.user_id and task.created_by.user.role == 'director':
                raise PermissionDenied("The Director's own task is reviewed by the Admin.")
            raise PermissionDenied('Only the person who reviews this task can do this.')

    def _require_manager(self, request, task):
        if not can_manage_task(request.user, task):
            raise PermissionDenied('Only the person who manages this task (the Director, or the Admin or Manager who created it) can do this.')

    def _respond(self, task):
        return Response(TaskSerializer(task, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['post'], url_path='acknowledge')
    def acknowledge(self, request, pk=None):
        task = self.get_object()
        self._require_assignee(request, task)
        self._transition(task, ('ASSIGNED',), 'ACKNOWLEDGED', request.user, 'Acknowledged')
        return self._respond(task)

    @action(detail=True, methods=['post'], url_path='start')
    def start_task(self, request, pk=None):
        task = self.get_object()
        self._require_assignee(request, task)
        self._transition(task, ('ACKNOWLEDGED', 'REWORK_REQUIRED', 'PENDING'), 'IN_PROGRESS', request.user, 'Work started')
        return self._respond(task)

    @action(detail=True, methods=['post'], url_path='submit-review')
    def submit_review(self, request, pk=None):
        task = self.get_object()
        self._require_assignee(request, task)
        if task.is_personal:
            raise ValidationError({'detail': 'A personal to-do has no review. Use "Mark as done".'})
        notes = (request.data.get('notes') or '').strip() or 'Submitted for review'
        self._transition(task, ('IN_PROGRESS',), 'SUBMITTED_FOR_REVIEW', request.user, notes)
        return self._respond(task)

    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, pk=None):
        task = self.get_object()
        self._require_reviewer(request, task)
        feedback = (request.data.get('feedback') or '').strip() or 'Approved'
        self._transition(task, ('SUBMITTED_FOR_REVIEW',), 'COMPLETED', request.user, feedback)
        return self._respond(task)

    @action(detail=True, methods=['post'], url_path='request-rework')
    def request_rework(self, request, pk=None):
        task = self.get_object()
        self._require_reviewer(request, task)
        reason = (request.data.get('reason') or '').strip()
        if not reason:
            raise ValidationError({'detail': 'Please write what needs to be changed.'})
        self._transition(task, ('SUBMITTED_FOR_REVIEW',), 'REWORK_REQUIRED', request.user, reason)
        return self._respond(task)

    @action(detail=True, methods=['post'], url_path='mark-done')
    def mark_done(self, request, pk=None):
        """Personal to-do: the owner closes it themselves (owner, 21 Dec 2026)."""
        task = self.get_object()
        if not task.is_personal or task.created_by_id != getattr(get_employee(request.user), 'id', None):
            raise PermissionDenied('Only your own personal to-do can be marked as done.')
        self._transition(task, OPEN_STATUSES, 'COMPLETED', request.user, 'Marked as done')
        return self._respond(task)

    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel(self, request, pk=None):
        task = self.get_object()
        if not can_cancel_task(request.user, task):
            if is_assignee(request.user, task) and can_manage_task(request.user, task):
                raise PermissionDenied('Your own task was already submitted for review. Only the reviewer can cancel it now.')
            self._require_manager(request, task)
        reason = (request.data.get('reason') or '').strip()
        if not reason:
            raise ValidationError({'detail': 'Please give a reason for cancelling the task.'})
        self._transition(task, OPEN_STATUSES, 'CANCELLED', request.user, reason)
        return self._respond(task)

    @action(detail=True, methods=['post'], url_path='comment')
    def add_comment(self, request, pk=None):
        task = self.get_object()
        if not (is_assignee(request.user, task) or can_manage_task(request.user, task) or can_review_task(request.user, task)):
            raise PermissionDenied('Only the assigned people, the Director or the task creator can comment.')
        comment_text = (request.data.get('comment') or '').strip()
        if not comment_text:
            return Response({'detail': 'Comment cannot be blank.'}, status=status.HTTP_400_BAD_REQUEST)

        comment = TaskComment.objects.create(task=task, author=request.user, comment=comment_text)
        return Response(TaskCommentSerializer(comment).data)
