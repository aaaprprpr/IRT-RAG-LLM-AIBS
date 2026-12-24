import { test, expect, type Page } from '@playwright/test'

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })

test('粘贴嵌套循环保留缩进，另一标签页的草稿不会被静默覆盖', async ({ page, context }) => {
  const path = '/#solve/P1048'
  const other = await context.newPage()
  await Promise.all([page.goto(path), other.goto(path)])
  await other.locator('.monaco-editor').first().waitFor()
  await page.locator('.monaco-editor').first().click()
  // Exercise the editor's paste handler without touching the system clipboard.
  const code = [
    't, n = map(int, input().split())',
    'dp = [0] * (t + 1)',
    'for _ in range(n):',
    '    w, v = map(int, input().split())',
    '    for i in range(t, w - 1, -1):',
    '        dp[i] = max(dp[i], dp[i-w] + v)',
    'print(dp[t])',
  ].join('\n')
  await page.evaluate((value) => {
    const clipboardData = new DataTransfer()
    clipboardData.setData('text/plain', value)
    document.activeElement!.dispatchEvent(
      new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true }),
    )
  }, code)
  await button(page, '运行代码').click()
  await expect(page.locator('.oj-outcome')).toContainText('样例 1 · 通过')
  await expect(other.locator('.oj-language')).toContainText('草稿冲突')
  await button(other, '载入另一份').click()
  await button(other, '运行代码').click()
  await expect(other.locator('.oj-outcome')).toContainText('样例 1 · 通过')
  await other.close()
})

async function writeProgram(page: Page, code: string) {
  await page.locator('.monaco-editor').first().click()
  await page.keyboard.press('Control+a')
  await page.keyboard.insertText(code)
  await expect(page.locator('.oj-language')).toContainText('已保存到本机')
}

async function submit(page: Page, student?: string) {
  await button(page, '提交答案').click()
  if (student) await page.getByLabel('匿名学生编号').fill(student)
  await button(page, '确认提交').click()
  await expect(page.locator('.oj-report .oj-outcome')).toBeVisible({ timeout: 20000 })
}

test('从学校题库在线作答，改错重交、载入历史与首次作答标定', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/#library?q=P1601')
  await page.getByText('仅看可判题', { exact: true }).click()
  await expect(page).toHaveURL(/gradable=true/)
  await page
    .locator('tr', { has: page.getByText('P1601', { exact: true }) })
    .getByRole('button', { name: '作答', exact: true })
    .click()
  await expect(page).toHaveURL(/#solve\/P1601/)
  await writeProgram(page, 'print(2)')
  await page.reload()
  await expect(page.locator('.monaco-editor .view-lines')).toContainText('print(2)')
  await button(page, '运行代码').click()
  await expect(page.locator('.oj-outcome')).toContainText('样例 1 · 通过')
  await submit(page, 'trial-A')
  await expect(page.locator('.oj-report')).toContainText('WA')
  await expect(page.locator('.oj-report')).toContainText('已计入作答标定')
  await writeProgram(page, 'print(int(input())+int(input()))')
  await button(page, '自定义输入').click()
  await page.getByLabel('自定义输入', { exact: true }).fill('9\n34')
  await page.keyboard.press('Control+Enter')
  await expect(page.locator('.oj-report')).toContainText('43')
  await submit(page)
  await expect(page.locator('.oj-report')).toContainText('AC')
  await expect(page.locator('.oj-report')).toContainText('已有标定结果不变')
  await button(page, '查看提交记录').click()
  await expect(page.locator('.oj-history details')).toHaveCount(2)
  await page.locator('.oj-history summary').last().click()
  await button(page, '载入代码').click()
  await page
    .getByRole('dialog')
    .getByRole('button', { name: /替.*换/ })
    .click()
  await expect(page.locator('.monaco-editor .view-lines')).toContainText('print(2)')
  await button(page, '返回题目详情').click()
  await page.getByRole('tab', { name: '评测管理' }).click()
  await expect(page.locator('.grading')).toContainText('1 人作答，1 人通过，共 2 次提交')
  await page.getByRole('button', { name: '作答标定' }).click()
  await expect(page.locator('main')).toContainText('trial-A')
  const matrix = await (await page.request.get('/api/matrix?source=observed')).json()
  const row = matrix.matrix.rows.find((r: { student: string }) => r.student === 'trial-A')
  expect(row.answers[matrix.matrix.items.indexOf('P1601')]).toBe(0)
  expect(errors).toEqual([])
})

test('教师开启计算题评测，学生输入答案并提交', async ({ page }) => {
  const id = 'OJ-CALC'
  const res = await page.request.post('/api/items', {
    data: {
      text: JSON.stringify({
        id,
        title: '奇数的个数',
        kind: 'calculation',
        statement: '从 1 到 10 一共有几个奇数？',
      }),
    },
  })
  expect(res.ok()).toBeTruthy()
  await page.goto('/#item/' + id)
  await page.getByRole('tab', { name: '评测管理' }).click()
  await button(page, '设置标准答案').click()
  await page.getByLabel('标准答案', { exact: true }).fill('5')
  await button(page, '审核并启用').click()
  await expect(page.locator('.grading')).toContainText('已启用正式评测')
  await button(page, '开始作答').click()
  await expect(page.locator('.monaco-editor')).toHaveCount(0)
  await page.getByLabel('计算题答案').fill('5')
  const submitted = page.waitForRequest('**/api/oj/items/OJ-CALC/submit')
  await submit(page, 'trial-B')
  expect((await submitted).postDataJSON()).not.toHaveProperty('language')
  await expect(page.locator('.oj-report')).toContainText('AC')
})

test('练习题只能调试，教师配置独立测试后可以提交，兼容窄屏', async ({ page }) => {
  const id = 'OJ-PROGRAM'
  const res = await page.request.post('/api/items', {
    data: {
      text: JSON.stringify({
        id,
        title: '整数的平方',
        statement: '读入一个整数 n，输出 n 的平方。',
      }),
    },
  })
  expect(res.ok()).toBeTruthy()
  await page.goto('/#solve/' + id)
  await writeProgram(page, 'print(int(input())**2)')
  await expect(button(page, '提交答案')).toBeDisabled()
  await page.getByLabel('自定义输入', { exact: true }).fill('6')
  await button(page, '运行代码').click()
  await expect(page.locator('.oj-report')).toContainText('36')
  await button(page, '返回题目详情').click()
  await page.getByRole('tab', { name: '评测管理' }).click()
  await button(page, '配置隐藏测试').click()
  const cases = [-10, 0, 7].map((x) => ({ input: String(x), output: String(x * x) }))
  await page
    .getByRole('dialog')
    .locator('input[type=file]')
    .setInputFiles({
      name: 'tests.json',
      mimeType: 'application/json',
      buffer: Buffer.from(JSON.stringify(cases)),
    })
  await button(page, '审核并启用').click()
  await expect(page.locator('.grading')).toContainText('3 组隐藏测试')
  await button(page, '开始作答').click()
  await writeProgram(page, 'print(int(input())**2)')
  await submit(page, 'trial-C')
  await expect(page.locator('.oj-report')).toContainText('AC')
  for (const width of [1280, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 810 })
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
      .toBeLessThanOrEqual(width)
  }
})
