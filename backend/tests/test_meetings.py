"""Meetings (requirement 4.11; owner decision 26 Nov 2026: only the Director creates meetings)."""
from datetime import date, timedelta

from django.test import TestCase, Client
from django.utils import timezone

from apps.accounts.models import User
from apps.employees.models import Employee
from apps.meetings.models import Meeting
from apps.tasks.models import Task

PASSWORD = 'AgenticX@2026'


class MeetingRulesTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.emps = {}
        for i, role in enumerate(['director', 'admin', 'manager', 'trainer', 'intern'], start=1):
            u = User.objects.create_user(username=role, email=f'{role}@agenticx.co.in', password=PASSWORD, role=role)
            self.emps[role] = Employee.objects.create(employee_id=f'AKSKL0200{i}', user=u, full_name=role.title(),
                                                      email=u.email, date_of_joining=date(2024, 1, 1))
        self._t = {}

    def h(self, role):
        if role not in self._t:
            r = self.client.post('/api/v1/auth/login/', {'email': f'{role}@agenticx.co.in', 'password': PASSWORD},
                                 content_type='application/json')
            self._t[role] = r.json()['token']
        return {'HTTP_AUTHORIZATION': f'Token {self._t[role]}'}

    def create(self, role='director', participants=('trainer',), title='Batch review'):
        return self.client.post('/api/v1/collab/meetings/', {
            'title': title, 'date_time': (timezone.now() + timedelta(days=1)).isoformat(), 'duration_minutes': 30,
            'location_or_link': 'Room 1', 'agenda': 'Progress', 'participants': [self.emps[p].id for p in participants],
        }, content_type='application/json', **self.h(role))

    def titles(self, role):
        d = self.client.get('/api/v1/collab/meetings/', **self.h(role)).json()
        return {m['title'] for m in d.get('results', d)}

    def test_only_director_creates(self):
        for role in ['admin', 'manager', 'trainer', 'intern']:
            self.assertEqual(self.create(role).status_code, 403, role)
        r = self.create()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['organizer'], self.emps['director'].id)
        self.assertEqual(r.json()['status'], 'UPCOMING')

    def test_visibility(self):
        self.create(participants=('trainer',), title='M1')
        self.create(participants=('intern',), title='M2')
        self.assertEqual(self.titles('director'), {'M1', 'M2'})
        self.assertEqual(self.titles('admin'), {'M1', 'M2'})
        self.assertEqual(self.titles('trainer'), {'M1'})
        self.assertEqual(self.titles('intern'), {'M2'})
        self.assertEqual(self.titles('manager'), set())

    def test_delete_permanently(self):
        # owner, 9 Dec 2026: Director or Admin delete; participants can't
        from apps.meetings.models import Meeting
        a = self.create(title='A').json()['id']
        b = self.create(title='B').json()['id']
        self.assertEqual(self.client.delete(f'/api/v1/collab/meetings/{a}/', **self.h('trainer')).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/v1/collab/meetings/{a}/', **self.h('director')).status_code, 204)
        self.assertEqual(self.client.delete(f'/api/v1/collab/meetings/{b}/', **self.h('admin')).status_code, 204)
        self.assertFalse(Meeting.objects.filter(id__in=[a, b]).exists())

    def test_cancel_needs_reason(self):
        mid = self.create().json()['id']
        url = f'/api/v1/collab/meetings/{mid}/'
        self.assertEqual(self.client.post(f'{url}cancel/', {}, content_type='application/json', **self.h('director')).status_code, 400)
        self.assertEqual(self.client.post(f'{url}cancel/', {'reason': 'x'}, content_type='application/json', **self.h('trainer')).status_code, 403)
        r = self.client.post(f'{url}cancel/', {'reason': 'Director travelling'}, content_type='application/json', **self.h('director'))
        self.assertEqual(r.json()['status'], 'CANCELLED')
        self.assertEqual(self.client.patch(url, {'title': 'y'}, content_type='application/json', **self.h('director')).status_code, 400)

    def test_action_items_done_by_assignee_and_convert_by_director(self):
        mid = self.create(participants=('trainer', 'intern')).json()['id']
        r = self.client.post('/api/v1/collab/actions/', {'meeting': mid, 'description': 'Prepare lab sheet',
                             'assignee': self.emps['trainer'].id, 'due_date': str(date.today() + timedelta(days=3))},
                             content_type='application/json', **self.h('director'))
        self.assertEqual(r.status_code, 201, r.content)
        aid = r.json()['id']
        self.assertEqual(self.client.post(f'/api/v1/collab/actions/{aid}/done/', {}, content_type='application/json', **self.h('intern')).status_code, 403)
        r = self.client.post(f'/api/v1/collab/actions/{aid}/done/', {}, content_type='application/json', **self.h('trainer'))
        self.assertTrue(r.json()['is_completed'])
        self.assertEqual(self.client.post(f'/api/v1/collab/actions/{aid}/convert-to-task/', **self.h('manager')).status_code, 403)
        r = self.client.post(f'/api/v1/collab/actions/{aid}/convert-to-task/', **self.h('director'))
        self.assertEqual(r.status_code, 200, r.content)
        task = Task.objects.get(id=r.json()['task_id'])
        self.assertTrue(task.task_code.startswith('TSK-'))
        self.assertEqual(list(task.assignees.all()), [self.emps['trainer']])
        self.assertIn('Batch review', task.description)
        self.assertEqual(self.client.post(f'/api/v1/collab/actions/{aid}/convert-to-task/', **self.h('director')).status_code, 400)
