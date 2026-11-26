import importlib.util
import os
from unittest.mock import patch

from odoo.tests.common import TransactionCase

from odoo.addons.generic_background_service.service import (
    background_service_registry,
)

from ..services.sync_task_types import (
    YodooBranchSyncTaskType,
    YodooSourceSyncTaskType,
)


class TestSourceSyncCreateChildren(TransactionCase):
    """ YodooSourceSyncTaskType.execute() must fan out exactly one
        branch_sync child per scannable branch, using create_children()'s
        homogeneous kwargs form (type_code / params_list).
    """

    def setUp(self):
        super().setUp()
        self.Task = self.env['generic.task.queue.task']
        self.worker = self.env['generic.task.queue.worker'].create({
            'uuid': 'source-sync-test-worker',
            'service_name': 'test.service',
            'state': 'active',
        })
        self.source = self.env['yodoo.git.source'].create({
            'name': 'Test Source',
        })
        self.branches = self.env['yodoo.git.source.branch'].create([
            {
                'name': '18.0',
                'git_source_id': self.source.id,
                'yodoo_serie_id': self.env.ref(
                    'yodoo_apps_database.yodoo_serie__18_0').id,
                'scan': True,
            },
            {
                'name': '17.0',
                'git_source_id': self.source.id,
                'yodoo_serie_id': self.env.ref(
                    'yodoo_apps_database.yodoo_serie__17_0').id,
                'scan': True,
            },
        ])

    def _make_running_parent(self):
        task = self.Task.create_task(
            'yodoo_apps_website.source_sync', name='Sync Test Source',
            params={'source_id': self.source.id})
        task.sudo().action_assign(self.worker)
        task.sudo().action_start()
        return task

    def test_execute_creates_one_child_per_scannable_branch(self):
        task = self._make_running_parent()
        branch_ids = self.branches.ids

        with patch.object(
            type(self.source), '_g_task__prepare_sync',
            return_value=branch_ids,
        ):
            YodooSourceSyncTaskType().execute(self.env, task)

        children = task.child_ids
        self.assertEqual(len(children), len(branch_ids))
        for child in children:
            self.assertEqual(
                child.type_code, 'yodoo_apps_website.branch_sync')
            self.assertEqual(child.channel, 'default')
        self.assertEqual(
            sorted(c.task_params['branch_id'] for c in children),
            sorted(branch_ids))
        for child in children:
            self.assertEqual(
                child.task_params['source_id'], self.source.id)

    def test_execute_puts_parent_in_waiting_state(self):
        task = self._make_running_parent()

        with patch.object(
            type(self.source), '_g_task__prepare_sync',
            return_value=self.branches.ids,
        ):
            YodooSourceSyncTaskType().execute(self.env, task)

        self.assertEqual(task.state, 'waiting')

    def test_execute_no_children_when_no_scannable_branches(self):
        """ Negative control: when there is nothing to scan, no child
            tasks are created and the source's last_time_synced is
            updated directly instead. """
        task = self._make_running_parent()
        synced_before = self.source.last_time_synced

        with patch.object(
            type(self.source), '_g_task__prepare_sync', return_value=[],
        ):
            result = YodooSourceSyncTaskType().execute(self.env, task)

        self.assertFalse(task.child_ids)
        self.assertEqual(result, {'status': 'done', 'branches': 0})
        self.assertNotEqual(self.source.last_time_synced, synced_before)


class TestSyncRunsOnDefaultChannel(TransactionCase):
    """ Branch sync is served by the stock generic_task_queue worker:
        no dedicated service pool, one branch at a time via _singleton.
    """

    def test_no_dedicated_branch_service(self):
        registered = (
            background_service_registry.BackgroundServiceRegistry
            ._registered_services)
        self.assertNotIn('yodoo_apps_website.sync_branch_service', registered)
        self.assertIn('generic.task.queue.service', registered)

    def test_sync_types_are_singleton(self):
        self.assertTrue(YodooBranchSyncTaskType._singleton)
        self.assertTrue(YodooSourceSyncTaskType._singleton)


class TestChannelMigration(TransactionCase):
    """ Unfinished branch_sync tasks left on the retired channel must move
        to default; otherwise their waiting parent blocks the
        unique_key of the source forever.
    """

    def _migrate(self):
        path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            'migrations', '18.0.1.6.0', 'post-migrate.py')
        spec = importlib.util.spec_from_file_location(
            'yodoo_apps_website_post_migrate', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.migrate(self.env.cr, '18.0.1.5.8')
        self.env['generic.task.queue.task'].invalidate_model()

    def _make_task(self, channel, state, retry_count=0):
        task = self.env['generic.task.queue.task'].create_task(
            'yodoo_apps_website.branch_sync', name='Legacy branch',
            params={'source_id': 0, 'branch_id': 0}, channel=channel,
            retry_policy='retry_any', max_retries=2)
        self.env.cr.execute(
            "UPDATE generic_task_queue_task "
            "SET state = %s, retry_count = %s WHERE id = %s",
            (state, retry_count, task.id))
        task.invalidate_recordset()
        return task

    def test_unfinished_tasks_move_to_default(self):
        pending = self._make_task('yodoo_sync_branch', 'pending')
        stuck = self._make_task('yodoo_sync_branch', 'stuck')
        self._migrate()
        self.assertEqual(pending.channel, 'default')
        self.assertEqual(stuck.channel, 'default')

    def test_failed_task_with_retries_left_moves_to_default(self):
        """ Auto-retry looks for failed tasks only in the channels of a
            worker, so a task awaiting retry must not stay behind. """
        failed = self._make_task('yodoo_sync_branch', 'failed', retry_count=1)
        self._migrate()
        self.assertEqual(failed.channel, 'default')

    def test_finished_and_foreign_tasks_untouched(self):
        done = self._make_task('yodoo_sync_branch', 'done')
        exhausted = self._make_task(
            'yodoo_sync_branch', 'failed', retry_count=2)
        other = self._make_task('other_channel', 'pending')
        self._migrate()
        self.assertEqual(done.channel, 'yodoo_sync_branch')
        self.assertEqual(exhausted.channel, 'yodoo_sync_branch')
        self.assertEqual(other.channel, 'other_channel')
