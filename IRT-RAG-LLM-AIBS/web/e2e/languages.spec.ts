import { expect, test, type Page } from '@playwright/test'

const languages = [
  { id: 'python', name: 'Python', version: '3.12' },
  { id: 'java', name: 'Java', version: 'OpenJDK 17' },
  { id: 'c', name: 'C', version: 'GCC 12' },
  { id: 'cpp', name: 'C++', version: 'GCC 12' },
]
const item = {
  id: 'LANG',
  version: 'v1',
  title: '测试语言选择',
  kind: 'program',
  statement: '输出数字 1。',
  skills: [],
  samples: [{ input: '', output: '1' }],
  gradable: true,
  reason: '',
  judge_engine: 'go-judge',
  judge_message: '',
  languages,
}
const endpoint = '**/api/oj/items/LANG'
const pick = (page: Page) => page.getByRole('combobox', { name: '编程语言' })
const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
const lines = (page: Page) => page.locator('.monaco-editor .view-lines')
const template = (page: Page) => button(page, '插入代码模板')

async function write(page: Page, code: string) {
  await page.locator('.monaco-editor').first().click()
  await page.keyboard.press('Control+a')
  await page.evaluate((value) => {
    const clipboardData = new DataTransfer()
    clipboardData.setData('text/plain', value)
    document.activeElement!.dispatchEvent(
      new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true }),
    )
  }, code)
  await expect(page.locator('.oj-language')).toContainText('已保存到本机')
}

// Mock the judge API here to keep these UI contract tests independent of installed compilers.
test('四种语言分开保存，恢复旧 Python 草稿，运行时发送所选语言', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('oj.draft.["LANG",""].v1', 'print(1)')
  })
  await page.route(endpoint, (route) => route.fulfill({ json: item }))
  const runs: string[] = []
  await page.route(endpoint + '/run', (route) => {
    runs.push(route.request().postDataJSON().language)
    return route.fulfill({ json: { actual: '', error: '', verdict: 'OK', ms: 4 } })
  })
  await page.goto('/#solve/LANG')
  await expect(pick(page)).toHaveValue('python')
  await expect(lines(page)).toContainText('print(1)')
  await template(page).click()
  await page
    .getByRole('dialog')
    .getByRole('button', { name: /取.*消/ })
    .click()
  await expect(lines(page)).toContainText('print(1)')
  for (const [id, text] of [
    ['python', 'print(1)'],
    ['java', 'public class Main'],
    ['c', '#include <stdio.h>'],
    ['cpp', '#include <iostream>'],
  ]) {
    await pick(page).selectOption(id)
    if (id !== 'python') {
      await expect(button(page, '运行代码')).toBeDisabled()
      await template(page).click()
    }
    await expect(lines(page)).toContainText(text)
    await button(page, '运行代码').click()
    await expect(page.locator('.oj-report')).toContainText('运行完成')
  }
  expect(runs).toEqual(['python', 'java', 'c', 'cpp'])
  await page.reload()
  await expect(pick(page)).toHaveValue('cpp')
  await expect(lines(page)).toContainText('#include <iostream>')
  await pick(page).selectOption('c')
  await expect(lines(page)).toContainText('#include <stdio.h>')
  await pick(page).selectOption('python')
  await expect(lines(page)).toContainText('print(1)')
})

test('编译错误标出出错行，历史载入仅替换目标语言的草稿', async ({ page }) => {
  const code = 'public class Main {\n    int x = ;\n}'
  const diagnostic = 'Main.java:2: error: illegal start of expression'
  const entry = {
    id: 1,
    item_id: item.id,
    student: 'lang-student',
    language: 'java',
    language_version: 'OpenJDK 17',
    engine: 'go-judge',
    code,
    verdict: 'CE',
    compile_output: diagnostic,
    ms: 0,
    passed: 0,
    total: 3,
    created_at: new Date().toISOString(),
    counted: true,
  }
  await page.route(endpoint, (route) => route.fulfill({ json: item }))
  await page.route(endpoint + '/run', (route) =>
    route.fulfill({ json: { actual: '', error: diagnostic, verdict: 'CE', ms: 0 } }),
  )
  await page.route(endpoint + '/submit', (route) => route.fulfill({ json: entry }))
  await page.route(endpoint + '/submissions?*', (route) => route.fulfill({ json: [entry] }))
  await page.goto('/#solve/LANG')
  await pick(page).selectOption('java')
  await write(page, code)
  await page.keyboard.press('Control+Enter')
  await expect(page.locator('.oj-report')).toContainText(diagnostic)
  const marker = page.locator('.monaco-editor .squiggly-error')
  await expect(marker.first()).toBeVisible()
  await button(page, '提交答案').click()
  await page.getByLabel('匿名学生编号').fill(entry.student)
  const submitted = page.waitForRequest(endpoint + '/submit')
  await button(page, '确认提交').click()
  const payload = (await submitted).postDataJSON()
  expect(payload).toMatchObject({ student: entry.student, language: 'java' })
  expect(payload.code.replace(/\r\n/g, '\n')).toBe(code)
  await expect(page.locator('.oj-report')).toContainText('编译错误 · CE')
  await expect(page.locator('.oj-report')).toContainText(diagnostic)
  await write(page, 'class Updated {}')
  await expect(marker).toHaveCount(0)
  await pick(page).selectOption('cpp')
  await write(page, 'int main() {}')
  await button(page, '提交记录').click()
  await page.locator('.oj-history summary', { hasText: 'Java' }).click()
  await button(page, '载入代码').click()
  await expect(page.getByRole('dialog')).toContainText('替换 Java 草稿')
  await page
    .getByRole('dialog')
    .getByRole('button', { name: /替.*换/ })
    .click()
  await expect(pick(page)).toHaveValue('java')
  await expect(lines(page)).toContainText('int x = ;')
  await expect(marker.first()).toBeVisible()
  await pick(page).selectOption('cpp')
  await expect(lines(page)).toContainText('int main() {}')
})

test('仅开启 Python 或评测离线时，仍能编写四种语言，快捷键不能绕过限制', async ({ page }) => {
  let offline = false
  await page.route(endpoint, (route) =>
    route.fulfill({
      json: {
        ...item,
        languages: offline ? [] : languages.slice(0, 1),
        judge_engine: offline ? 'unavailable' : 'wasi',
        judge_message: offline ? '评测暂不可用。' : '',
      },
    }),
  )
  const requests: string[] = []
  await page.route(endpoint + '/*', (route) => {
    requests.push(route.request().url())
    return route.abort()
  })
  await page.goto('/#solve/LANG')
  await expect(pick(page).locator('option')).toHaveCount(4)
  await pick(page).selectOption('c')
  await write(page, 'int main(void) {}')
  await expect(button(page, '运行代码')).toBeDisabled()
  await expect(button(page, '提交答案')).toBeDisabled()
  await page.keyboard.press('Control+Enter')
  await page.keyboard.press('Control+Shift+Enter')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await pick(page).selectOption('python')
  await template(page).click()
  await expect(button(page, '运行代码')).toBeEnabled()
  offline = true
  await page.reload()
  await expect(page.locator('.oj-notice')).toContainText('评测暂不可用')
  await expect(button(page, '运行代码')).toBeDisabled()
  await expect(button(page, '提交答案')).toBeDisabled()
  await pick(page).selectOption('c')
  await expect(lines(page)).toContainText('int main(void) {}')
  expect(requests).toEqual([])
})

test('不同标签页可独立写不同语言，编辑同一份草稿时先处理冲突', async ({ page, context }) => {
  await context.route(endpoint, (route) => route.fulfill({ json: item }))
  await context.addInitScript(() => sessionStorage.setItem('oj.student', 'multi-tab'))
  const other = await context.newPage()
  await Promise.all([page.goto('/#solve/LANG'), other.goto('/#solve/LANG')])
  await pick(page).selectOption('c')
  await pick(other).selectOption('java')
  await write(page, 'int main(void) {}')
  await write(other, 'class Main {}')
  await expect(pick(other)).toBeEnabled()
  await pick(other).selectOption('c')
  await expect(lines(other)).toContainText('int main(void) {}')
  await write(page, 'int main(void) { return 1; }')
  await expect(other.locator('.oj-language')).toContainText('草稿冲突')
  await expect(button(other, '提交答案')).toBeDisabled()
  await button(other, '载入另一份').click()
  await expect(lines(other)).toContainText('return 1;')
  await pick(other).selectOption('java')
  await expect(lines(other)).toContainText('class Main {}')
  await other.close()
})
