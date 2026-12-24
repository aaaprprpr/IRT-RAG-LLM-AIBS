import { test, expect } from '@playwright/test'

test('旧运行环境链接直接打开可搜索的题库，桌面和移动导航均无诊断入口', async ({ page }) => {
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 880 })
    await page.goto('/?v=deepseek#environment')
    await expect(page).toHaveTitle('算法题库')
    const search = page.getByPlaceholder('搜索题号、标题或题面内容')
    await expect(search).toBeVisible()
    await expect(page).toHaveURL('/#library')
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await search.fill('P1048')
    await expect(page.locator('td.id-cell').getByText('P1048', { exact: true })).toBeVisible()

    if (width === 390) {
      const toggle = page.getByRole('button', { name: '打开导航' })
      const title = page.getByRole('heading', { level: 1, name: '算法题库' })
      const [buttonBox, titleBox] = await Promise.all([toggle.boundingBox(), title.boundingBox()])
      expect(Math.abs(buttonBox!.y - titleBox!.y)).toBeLessThan(6)
      await toggle.click()
      await expect(page.locator('.mobile-side')).toBeVisible()
    }
    const sidebar = page.locator('.side:visible')
    await expect(sidebar.locator('> nav:first-child')).toHaveCount(1)
    await expect(page.getByRole('button', { name: '题库管理' })).toBeVisible()
    await expect(page.getByRole('button', { name: '数据与运行环境' })).toHaveCount(0)
    await expect(page.locator('.settings, .ant-modal')).toHaveCount(0)
    await expect(page.locator('body')).not.toContainText(
      /数据与运行环境|模型与判题|DeepSeek Harness|deepseek-account\/deepseek-flash|DeepSeek V4\.1 Flash/i,
    )
  }
})

test('学校题库查找、四路检索、手动算子与窄屏布局', async ({ page }) => {
  await page.goto('/')
  await page.getByPlaceholder('搜索题号、标题或题面内容').fill('P1048')
  await page.locator('td.id-cell').getByText('P1048', { exact: true }).click()
  await page.getByRole('tab', { name: '四路检索' }).click()
  await expect(page.locator('.materials section')).toHaveCount(4)
  await page.getByRole('button', { name: '增强题目' }).click()
  await page.getByText('计算题', { exact: true }).click()
  await page.getByRole('switch').click()
  await expect(page.locator('.op .ant-slider')).toHaveCount(4)
  for (const width of [390, 768, 1280]) {
    await page.setViewportSize({ width, height: 880 })
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
      .toBeLessThanOrEqual(width)
  }
})

test('教师题目录入、修改、导入缺失作答', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: '录入题目' }).click()
  await page.getByPlaceholder('输入题目名称').fill('端到端测试样题')
  await page.locator('textarea').first().fill('输入两个整数，求它们的和。')
  await page.getByText('保存到题库').click()
  await page.getByText('题目属性').waitFor({ timeout: 20000 })
  const key = page.url().split('/').pop()!
  await page.getByRole('button', { name: /编.*辑/ }).click()
  await page.getByPlaceholder('输入题目名称').fill('两数之和')
  await page.getByText('保存修改').click()
  await expect(page.locator('h1')).toContainText('两数之和', { timeout: 20000 })
  // Practice submissions may already exist in this test server's database.
  const { stats } = await (await page.request.get('/api/matrix?source=observed')).json()
  await page.getByText('作答标定', { exact: true }).click()
  await page.getByText('导入作答').click()
  await page
    .locator('input[type=file]')
    .first()
    .setInputFiles({
      name: 'observed.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from('student,item_id,correct\nA,' + key + ',1\nB,' + key + ',0\nA,P1425,0'),
    })
  await page.getByText('导入并标定').click()
  await expect(page.locator('main')).toContainText(
    `${stats.students + 2} 名学生，${stats.responses + 3} 条作答`,
    { timeout: 20000 },
  )
  const grid = page.getByRole('region', { name: '学生与题目作答矩阵' })
  const columns = await grid.locator('thead th').allTextContents()
  const answer = (student: string, id: string) => {
    const column = columns.indexOf(id)
    expect(column).toBeGreaterThan(1)
    const row = grid.getByRole('row').filter({
      has: page.getByRole('rowheader', { name: student, exact: true }),
    })
    return row.locator('td').nth(column - 1)
  }
  await expect(answer('A', key)).toHaveText('1')
  await expect(answer('B', key)).toHaveText('0')
  await expect(answer('A', 'P1425')).toHaveText('0')
  await expect(answer('B', 'P1425')).toHaveText('—')
})
