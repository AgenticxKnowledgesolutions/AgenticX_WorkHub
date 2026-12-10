from datetime import timedelta

from django.utils import timezone
from rest_framework import permissions, serializers, viewsets, mixins
from rest_framework.decorators import action
from rest_framework.response import Response

from .alerts import build_alerts
from .models import Notification

KEEP_DAYS = 90  # older notifications are removed automatically


class NotificationSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = ['id', 'category', 'level', 'title', 'message', 'link', 'is_read', 'created_at', 'actor_name']

    def get_actor_name(self, obj):
        u = obj.actor
        if not u:
            return ''
        emp = getattr(u, 'employee', None)
        return emp.full_name if emp else (u.get_full_name() or u.email)


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Each person sees only their own notifications."""
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = Notification.objects.filter(recipient=self.request.user).select_related('actor', 'actor__employee')
        if self.request.query_params.get('unread') == '1':
            qs = qs.filter(is_read=False)
        if self.request.query_params.get('category'):
            qs = qs.filter(category=self.request.query_params['category'])
        return qs

    @action(detail=False, methods=['get'])
    def summary(self, request):
        """Everything the bell needs in one call: live reminders, unread count and the latest notifications."""
        Notification.objects.filter(recipient=request.user,
                                    created_at__lt=timezone.now() - timedelta(days=KEEP_DAYS)).delete()
        try:
            from .reminders import send_due_meeting_reminders
            send_due_meeting_reminders()  # meeting reminders go out on any bell refresh
        except Exception:  # never break the bell
            pass
        try:
            from apps.attendance.no_checkin import mark_no_checkin
            mark_no_checkin()  # after 5 PM: no check-in -> Loss of Pay (owner, 2 Dec 2026)
        except Exception:
            pass
        mine = self.get_queryset()
        return Response({
            'alerts': build_alerts(request.user),
            'unread': mine.filter(is_read=False).count(),
            'items': NotificationSerializer(mine[:30], many=True).data,
        })

    @action(detail=True, methods=['post'], url_path='read')
    def mark_read(self, request, pk=None):
        n = self.get_queryset().filter(pk=pk).first()
        if n and not n.is_read:
            n.is_read, n.read_at = True, timezone.now()
            n.save(update_fields=['is_read', 'read_at'])
        return Response({'ok': True})

    @action(detail=False, methods=['post'], url_path='read-all')
    def mark_all_read(self, request):
        count = self.get_queryset().filter(is_read=False).update(is_read=True, read_at=timezone.now())
        return Response({'marked': count})
