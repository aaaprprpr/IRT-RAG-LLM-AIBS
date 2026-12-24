import { useState, useEffect } from 'react'
import { Alert, App, Button, Empty, Input, Modal, Radio, Spin, Tabs } from 'antd'
import {
  Download,
  Plus,
  UserRoundCheck,
  ChevronRight,
  Check,
  RotateCcw,
  CircleAlert,
  Square,
  Save,
} from 'lucide-react'
import {
  api,
  Item,
  IRT,
  Nav,
  Evidence,
  useData,
  fmt,
  pct,
  sign,
  modes,
  ops,
  simple,
  types,
  active,
  Pending,
  Back,
  Statement,
  Materials,
} from './common'
import CodeCheck, { JudgeReport } from './CodeCheck'

type Round = {
  mode: string
  round: number
  valid: boolean
  reached: boolean
  message: string
  diff: Record<string, number>
  item?: Item
  check?: JudgeReport
  original_check?: JudgeReport
  verification?: { ok: boolean; reason: string }
  delta?: number
  prediction?: IRT
  solver?: IRT & { passed: number; rate: number; error: number; note: string }
  evidence: Evidence
  saved: boolean
  attempts: { ok: boolean; code?: string; answer?: string; check?: JudgeReport }[]
  reviews: { score: number; note: string }[]
}
type Metric = {
  mode: string
  rounds: number
  valid: number
  delta: number | null
  target_mae: number | null
  proxy_mae: number | null
  observed_mae: number | null
  success: number | null
  code_rate: number | null
  ratings: number
  rating: number | null
}
type Run = {
  id: string
  time: string
  status: string
  stage: string
  mode?: string
  step?: number
  parent: Item
  valid: number
  count: number
  metrics: Metric[]
  model: { model: string; solver: string }
  config: {
    kind: string
    compare: boolean
    mode: string
    target: number
    tolerance: number
    rounds: number
    samples: number
    seed?: number
  }
  results: Round[]
}
const statusText: Record<string, string> = {
  queued: '排队中',
  running: '运行中',
  done: '已完成',
  partial: '部分通过',
  failed: '未通过',
  cancelled: '已取消',
  cancelling: '取消中',
  interrupted: '已中断',
}
function Status({ run: r }: { run: Run }) {
  return (
    <span className={'status ' + r.status}>
      {active(r.status) && <Spin size="small" />}
      {statusText[r.status]}
    </span>
  )
}

export function RunList({ nav, compare }: { nav: Nav; compare: boolean }) {
  const { data, error } = useData<Run[]>('runs', 0, 3800)
  const [show, open] = useState(false)
  const [search, setSearch] = useState('')
  const [query, set] = useState('')
  const { data: opts } = useData<{ rows: Item[] }>(
    show ? 'items?limit=30&q=' + encodeURIComponent(query) : '',
  )
  const list = data?.filter(
    (r) =>
      compare === r.config.compare &&
      (r.id + r.parent.title + r.parent.id).toLowerCase().includes(search.toLowerCase()),
  )
  return (
    <>
      <header className="page-head">
        <h1>{compare ? '对比实验' : '增强记录'}</h1>
        <div className="actions">
          {compare && (
            <Button icon={<UserRoundCheck size={16} />} onClick={() => nav('blind')}>
              教师盲评
            </Button>
          )}
          <Button type="primary" icon={<Plus size={16} />} onClick={() => open(true)}>
            {compare ? '新建实验' : '新建增强'}
          </Button>
        </div>
      </header>
      <div className="filters">
        <Input
          className="search"
          placeholder="按母题名称、题号或任务编号查找"
          allowClear
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      {!list ? (
        <Pending error={error} />
      ) : !list.length ? (
        <Empty
          description={
            search
              ? '未找到相关记录'
              : compare
                ? '选择一道母题，比较三种检索策略的生成结果。'
                : '还没有增强记录，请先选择一道母题。'
          }
        />
      ) : (
        <div className="table-wrap">
          <table className="run-table">
            <thead>
              <tr>
                <th>母题</th>
                <th>题型</th>
                <th>{compare ? '实验分组' : '检索策略'}</th>
                <th>目标 b</th>
                <th>有效 / 尝试</th>
                <th>任务状态</th>
                <th>创建时间</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {list.map((r) => (
                <tr
                  key={r.id}
                  onClick={() => nav('run/' + r.id + '/' + (compare ? 'compare' : 'history'))}
                >
                  <td>
                    <button className="title-cell">{simple(r.parent.title)}</button>
                    <small>{r.parent.id}</small>
                  </td>
                  <td>{types[r.config.kind]}</td>
                  <td>{compare ? '三组对照' : modes[r.config.mode]}</td>
                  <td>{fmt(r.config.target)}</td>
                  <td>
                    {r.valid} / {r.count}
                  </td>
                  <td>
                    <Status run={r} />
                  </td>
                  <td>{r.time.replace('T', ' ').slice(0, 16)}</td>
                  <td>
                    <ChevronRight size={15} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Modal title="选择母题" open={show} onCancel={() => open(false)} footer={null}>
        <Input
          placeholder="搜索题号或题目"
          autoFocus
          allowClear
          onChange={(e) => set(e.target.value)}
          value={query}
        />
        <div className="pick">
          {opts?.rows
            .filter((t) => !t.incomplete)
            .map((t) => (
              <button key={t.id} onClick={() => nav('setup/' + t.id + (compare ? '/compare' : ''))}>
                <small>{t.id}</small>
                <span>{simple(t.title)}</span>
                <ChevronRight size={14} />
              </button>
            ))}
          {opts && !opts.rows.length && <Empty description="无匹配题目" />}
        </div>
      </Modal>
    </>
  )
}
function Metrics({ data }: { data: Metric[] }) {
  return (
    <section className="metrics">
      <h2>分组结果</h2>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>策略</th>
              <th>有效 / 总轮</th>
              <th>平均 Δb</th>
              <th>目标偏差</th>
              <th>模型 MAE</th>
              <th>实测 MAE</th>
              <th>解题成功率</th>
              <th>代码通过率</th>
              <th>盲评均分</th>
            </tr>
          </thead>
          <tbody>
            {data.map((m) => (
              <tr key={m.mode}>
                <td>{modes[m.mode]}</td>
                <td>
                  {m.valid} / {m.rounds}
                </td>
                <td>{m.delta === null ? '—' : sign(m.delta)}</td>
                <td>{fmt(m.target_mae)}</td>
                <td>{fmt(m.proxy_mae)}</td>
                <td>{fmt(m.observed_mae)}</td>
                <td>{pct(m.success)}</td>
                <td>{pct(m.code_rate)}</td>
                <td>{m.ratings ? fmt(m.rating, 1) + ' / 5（' + m.ratings + '）' : '未评分'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details className="hint">
        <summary>指标口径</summary>
        <p>
          Δb 为预测难度相对母题的增量。目标偏差、模型 MAE、实测 MAE
          分别对比目标难度、固定解题模型的难度代理值、入库后由学生作答标定的
          b。均按有效轮次取平均绝对误差，缺少数据时留空。
        </p>
        <p>
          独立作答整题通过才算成功。代码通过率按所有实际执行的最终参考样例计算，包含失败轮次。评分来自教师逐题盲评。
        </p>
      </details>
    </section>
  )
}
function Result({ r, save, busy }: { r: Round; save: () => void; busy: boolean }) {
  const q = r.item
  const pred = r.prediction
  const solver = r.solver
  const tabItems = []
  if (q)
    tabItems.push({
      key: 'statement',
      label: '生成题面',
      children: (
        <>
          <h2>{q.title}</h2>
          <Statement text={q.statement} />
          {q.kind === 'program' && q.tests?.length ? (
            <>
              <h3>样例</h3>
              <div className="samples">
                <pre>{q.tests[0].input}</pre>
                <pre>{q.tests[0].output}</pre>
              </div>
            </>
          ) : null}
          <details>
            <summary>参考解法与易错点</summary>
            <Statement
              text={
                (q.kind === 'calculation' ? '答案 ' + q.tests?.[0]?.output + '\n\n' : '') +
                q.solution +
                '\n\n' +
                q.pitfall
              }
            />
          </details>
        </>
      ),
    })
  if (q?.code && q.tests)
    tabItems.push({
      key: 'judge',
      label: '代码测试 ' + (r.check ? r.check.passed + '/' + r.check.total : ''),
      children: <CodeCheck code={q.code} tests={q.tests} initial={r.check} />,
    })
  tabItems.push({
    key: 'model',
    label: '评测明细',
    children: (
      <div className="analysis">
        <h3>算子与预测</h3>
        <p>
          {Object.entries(r.diff)
            .filter((e) => e[1])
            .map(([k, v]) => ops[k] + ' × ' + v)
            .join('　')}
        </p>
        <p>{q?.change}</p>
        {r.verification && <p>模型核对　{r.verification.reason}</p>}
        {pred && (
          <p>
            算子难度先验 {fmt(pred.prior_delta)}　题面修正 {fmt(pred.text_delta)}　预测 a ={' '}
            {fmt(pred.a)}
          </p>
        )}
        {r.original_check && (
          <Alert
            showIcon
            type="warning"
            title="原样例与参考程序不一致，已使用独立解题交叉核对，通过后修正。原值保留在导出记录中。"
          />
        )}
        {solver && (
          <>
            <h3>固定模型作答</h3>
            <p>
              成功 {solver.passed} / {solver.n} 次　代理难度 {fmt(solver.b)}　与预测绝对差{' '}
              {fmt(solver.error)}
            </p>
            <p className="hint">{solver.note} 不能替代学生实测。</p>
          </>
        )}
        {r.attempts.map((a, i) => (
          <details key={i}>
            <summary>
              第 {i + 1} 次 · {a.ok ? '通过' : '未通过'}
            </summary>
            <pre>{a.code || a.answer}</pre>
            {a.check?.results.map((x, j) => (
              <p key={j}>
                样例 {j + 1}　{x.verdict}　{fmt(x.ms, 0)} ms　{x.error}
              </p>
            ))}
          </details>
        ))}
        {r.reviews.map((v, i) => (
          <p key={i}>
            盲评 {v.score} / 5　{v.note}
          </p>
        ))}
      </div>
    ),
  })
  tabItems.push({ key: 'context', label: '检索材料', children: <Materials evidence={r.evidence} /> })
  return (
    <section className="result">
      <div className="result-top">
        <span className={r.valid ? 'inline' : 'inline error'}>
          {r.valid ? <Check size={16} /> : <CircleAlert size={16} />}
          {r.message}
        </span>
        {r.valid &&
          (r.saved ? (
            <span className="actions">
              <a href={'#item/' + q?.id}>查看入库题目</a>
              <a href={'#item/' + q?.id + '/grading'}>评测管理</a>
            </span>
          ) : (
            <Button loading={busy} type="primary" icon={<Save size={15} />} onClick={save}>
              保存到题库
            </Button>
          ))}
      </div>
      {pred && (
        <div className="facts">
          <div>
            <label>预测难度 b</label>
            <strong>{fmt(pred.b)}</strong>
          </div>
          <div>
            <label>难度变化</label>
            <strong>{sign(r.delta!)}</strong>
          </div>
          <div>
            <label>解题成功率</label>
            <strong>{pct(solver?.rate)}</strong>
          </div>
          <div>
            <label>参考程序通过率</label>
            <strong>{r.check ? pct(r.check.passed / r.check.total) : '—'}</strong>
          </div>
        </div>
      )}
      <Tabs items={tabItems} />
    </section>
  )
}

export function RunView({ id, nav, refresh }: { id: string; nav: Nav; refresh: () => void }) {
  const [idx, select] = useState<number | null>(null)
  const [ver, update] = useState(0)
  const [stop, pause] = useState(false)
  const [busy, setBusy] = useState(false)
  const { message } = App.useApp()
  const { data: r, error } = useData<Run>('runs/' + id, ver, stop ? 0 : 2200)
  useEffect(() => {
    if (r && !active(r.status)) pause(true)
  }, [r])
  if (!r) return <Pending error={error} />
  const running = active(r.status)
  const c = r.config
  const validIndex = r.results.map((x) => x.valid).lastIndexOf(true)
  const current = idx ?? (running || validIndex < 0 ? r.results.length - 1 : validIndex)
  const rec = r.results[current]
  async function act(action: string) {
    setBusy(true)
    try {
      await api('runs/' + id + '/' + action, {})
      if (action !== 'cancel') {
        refresh()
        message.success('已入库，知识库已同步更新')
      }
      update((x) => x + 1)
    } catch (e) {
      message.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <Back onClick={() => nav(c.compare ? 'compare' : 'history')}>
        {c.compare ? '返回对比实验' : '返回增强记录'}
      </Back>
      <div className="page-head item-head">
        <h1>
          {simple(r.parent.title)} <Status run={r} />
        </h1>
        <div className="actions">
          <Button href={'/api/runs/' + id + '/export'} icon={<Download size={15} />}>
            导出记录
          </Button>
          {running ? (
            <Button
              danger
              disabled={r.status === 'cancelling'}
              loading={busy}
              icon={<Square size={15} />}
              onClick={() => act('cancel')}
            >
              取消任务
            </Button>
          ) : (
            <Button
              onClick={() => nav('setup/' + r.parent.id + (c.compare ? '/compare' : ''))}
              icon={<RotateCcw size={15} />}
            >
              重新配置
            </Button>
          )}
        </div>
      </div>
      <div className="run-info">
        <a href={'#item/' + r.parent.id}>母题 {r.parent.id}</a>
        <span>{types[c.kind]}</span>
        <span>母题 b　{fmt(r.parent.irt.b)}</span>
        <span>
          目标 b　{fmt(c.target)} ± {fmt(c.tolerance)}
        </span>
        <span>{r.time.replace('T', ' ')}</span>
      </div>
      <details className="hint config">
        <summary>模型与生成参数</summary>生成模型　{r.model.model}
        <br />
        固定解题模型　{r.model.solver}
        <br />
        每组最多 {c.rounds} 轮，每轮独立作答 {c.samples} 次。
        {c.seed !== undefined && <>历史生成种子基数 {c.seed}。</>}
      </details>
      {running && (
        <Alert
          type="info"
          showIcon
          title={(r.mode ? modes[r.mode] + ' · 第 ' + r.step + ' 轮　' : '') + r.stage}
          description="可切换到其他页面，稍后从记录中查看进度。"
        />
      )}
      {!running && (!r.valid || r.status === 'partial') && (
        <Alert type="warning" title={r.stage} showIcon />
      )}
      {c.compare && r.metrics.length > 0 && <Metrics data={r.metrics} />}
      {rec && (
        <div className="rounds">
          <div className="round-list">
            <h3>各轮结果</h3>
            {r.results.map((a, i) => (
              <button key={i} className={current === i ? 'chosen' : ''} onClick={() => select(i)}>
                <span>
                  {modes[a.mode]} · 第 {a.round} 轮
                </span>
                <small>
                  {a.reached ? '预测达标' : a.valid ? '未达目标' : '验证未通过'}　
                  {a.prediction ? 'b ' + fmt(a.prediction.b) : ''}
                </small>
              </button>
            ))}
          </div>
          <Result key={current} r={rec} save={() => act('save/' + current)} busy={busy} />
        </div>
      )}
    </>
  )
}

export function Blind({ nav }: { nav: Nav }) {
  const [reviewer, assign] = useState('')
  const [name, setName] = useState('')
  const [ver, update] = useState(0)
  const [rating, setRate] = useState(0)
  const [note, change] = useState('')
  const [busy, setBusy] = useState(false)
  const { message } = App.useApp()
  const { data, error } = useData<{
    remaining: number
    token: string
    title: string
    kind: string
    statement: string
  }>(reviewer ? 'blind?reviewer=' + encodeURIComponent(reviewer) : '', ver)
  async function submit() {
    setBusy(true)
    try {
      await api('blind', { reviewer, token: data!.token, score: rating, note })
      message.success('已记录评分')
      update((v) => v + 1)
      setRate(0)
      change('')
    } catch (e) {
      message.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <Back onClick={() => nav('compare')}>返回对比实验</Back>
      <header className="page-head">
        <h1>教师盲评</h1>
        {reviewer && (
          <Button
            onClick={() => {
              assign('')
              setRate(0)
              change('')
            }}
          >
            切换评审
          </Button>
        )}
      </header>
      {!reviewer ? (
        <section className="blind-entry">
          <p>随机展示对比实验中通过验证的题目，隐藏生成策略、轮次和模型结果。请独立评估题目质量。</p>
          <div className="inline">
            <Input
              value={name}
              maxLength={64}
              onChange={(e) => setName(e.target.value)}
              placeholder="匿名评审编号"
            />
            <Button type="primary" disabled={!name.trim()} onClick={() => assign(name.trim())}>
              开始盲评
            </Button>
          </div>
        </section>
      ) : !data ? (
        <Pending error={error} />
      ) : !data.remaining ? (
        <Empty description="当前没有未评题目" />
      ) : (
        <div className="setup-layout">
          <section className="paper">
            <h2>{data.title}</h2>
            <Statement text={data.statement} />
          </section>
          <section className="params">
            <h3>
              题目质量　<small>余 {data.remaining} 题</small>
            </h3>
            <p className="hint">综合考虑题意清晰度、可解性与教学价值。</p>
            <Radio.Group value={rating} onChange={(e) => setRate(e.target.value)} className="rating">
              {['存在严重错误', '需大幅修改', '基本可用', '质量良好', '可直接用于教学'].map((t, i) => (
                <Radio key={t} value={i + 1}>
                  {i + 1} 分　{t}
                </Radio>
              ))}
            </Radio.Group>
            <Input.TextArea
              rows={4}
              maxLength={1000}
              value={note}
              onChange={(e) => change(e.target.value)}
              placeholder="评语（选填）"
            />
            <Button type="primary" disabled={!rating} loading={busy} onClick={submit} block>
              提交并继续
            </Button>
          </section>
        </div>
      )}
    </>
  )
}
