import importlib.util
import unittest
from unittest.mock import patch

from codelaboon import __version__
from tests.release_version import VERSION


def task(identity):
    return {'id': identity, 'title': identity, 'objective': identity, 'engine': 'omp', 'state': 'queued', 'elevation': 'none'}


@unittest.skipUnless(importlib.util.find_spec('textual'), 'Optional Textual extra')
class TaskRefreshTests(unittest.IsolatedAsyncioTestCase):
    async def run_app(self, check):
        from codelaboon.task_tui import TaskApp
        state = {'tasks': [], 'worker': {'running': False}}
        with patch('codelaboon.task_api.snapshot', return_value=state), \
                patch('codelaboon.task_api.conversation', return_value={'events': [], 'messages': []}), \
                patch('codelaboon.task_api.logs', return_value={'text': ''}):
            app = TaskApp('first')
            async with app.run_test(size=(100, 40)) as pilot:
                state['tasks'] = [task('first'), task('second')]
                await check(app, pilot)

    async def test_a_refresh_still_running_while_the_app_closes_is_harmless(self):
        from textual.widgets import ListView

        async def check(app, pilot):
            listing = app.query_one('#tasks', ListView)
            clear = listing.clear

            async def clear_then_close():
                await clear()
                await app.query_one('#chat').remove()

            listing.clear = clear_then_close
            await app.action_refresh()

        await self.run_app(check)

    async def test_overlapping_refreshes_list_each_task_once(self):
        import asyncio
        from textual.widgets import ListView

        async def check(app, pilot):
            await asyncio.gather(app.action_refresh(), app.action_refresh())
            await pilot.pause()
            self.assertEqual(len(app.screen.query_one('#tasks', ListView).children), 2)

        await self.run_app(check)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
