"""Playwright 对解释器 Session 协议的实现。只在作业镜像里导入。"""

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import expect, sync_playwright

from interpreter import EnvError, StepFailed


class PlaywrightSession:
    def __init__(self, case):
        self.case = case
        self.last_extracts = {}
        self.last_screenshot = ''
        self._playwright = None
        self.browser = None
        self.context = None
        self.page = None

    def start(self):
        self._playwright = sync_playwright().start()
        self.browser = self._playwright.chromium.launch(headless=bool(self.case.get('headless', True)))
        kwargs = {'viewport': self.case.get('viewport') or {'width': 1440, 'height': 900}}
        storage = self.case.get('storage_state_path') or ''
        if storage:
            kwargs['storage_state'] = storage
        self.context = self.browser.new_context(**kwargs)
        self.context.tracing.start(screenshots=True, snapshots=True, sources=False)
        self.page = self.context.new_page()
        self.page.set_default_timeout(int(self.case.get('action_timeout_ms') or 30000))

    def close(self):
        if self.context is not None:
            try:
                self.context.close()
            except Exception:
                pass
        if self.browser is not None:
            try:
                self.browser.close()
            except Exception:
                pass
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass

    def stop_trace(self, save):
        if self.context is None:
            return
        if save:
            self.context.tracing.stop(path='/work/trace.zip')
        else:
            self.context.tracing.stop()

    def goto(self, url):
        try:
            self.page.goto(url)
        except Exception as exc:
            text = str(exc)
            if 'net::ERR_' in text:
                raise EnvError(text) from exc
            raise StepFailed(text) from exc

    def click(self, locator):
        self._call(lambda: self._locator(locator).click())

    def fill(self, locator, value):
        self._call(lambda: self._locator(locator).fill(value))

    def press(self, locator, key):
        self._call(lambda: self._locator(locator).press(key))

    def expect_url(self, url):
        self._call(lambda: expect(self.page).to_have_url(url))

    def expect_text(self, text, exact):
        def check():
            expect(self.page.get_by_text(text, exact=exact)).to_be_visible()

        try:
            self._call(check)
        except StepFailed as exc:
            raise StepFailed(exc.error or 'expected visible text', expected=text, actual=self.body_text()) from exc

    def expect_visible(self, locator):
        self._call(lambda: expect(self._locator(locator)).to_be_visible())

    def expect_hidden(self, locator):
        self._call(lambda: expect(self._locator(locator)).to_be_hidden())

    def screenshot(self, seq):
        import os
        directory = '/work/steps'
        os.makedirs(directory, exist_ok=True)
        relative = 'steps/%s.png' % seq
        self.page.screenshot(path='/work/' + relative)
        return relative

    def body_text(self):
        try:
            return self.page.locator('body').inner_text(timeout=1000)[:2000]
        except Exception:
            return ''

    def current_url(self):
        return self.page.url or ''

    def _locator(self, spec):
        by = (spec or {}).get('by')
        if by == 'testid':
            return self.page.get_by_test_id(spec.get('value') or '')
        if by == 'role':
            return self.page.get_by_role(spec.get('role') or 'button', name=spec.get('name') or '')
        if by == 'text':
            return self.page.get_by_text(spec.get('value') or '', exact=bool(spec.get('exact', False)))
        if by == 'css':
            return self.page.locator(spec.get('value') or 'body')
        raise StepFailed('bad locator')

    def _call(self, fn):
        try:
            fn()
        except StepFailed:
            raise
        except PlaywrightTimeout as exc:
            raise StepFailed(str(exc)) from exc
        except AssertionError as exc:
            raise StepFailed(str(exc)) from exc
        except Exception as exc:
            text = str(exc)
            if 'net::ERR_' in text or 'Target closed' in text or 'Browser closed' in text:
                raise EnvError(text) from exc
            raise StepFailed(text) from exc
