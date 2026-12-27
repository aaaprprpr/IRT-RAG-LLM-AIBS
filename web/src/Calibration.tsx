import { useEffect, useState } from 'react'
import {
  Alert,
  App,
  Button,
  Checkbox,
  Drawer,
  Empty,
  Modal,
  Pagination,
  Spin,
  Tabs,
  Upload,
} from 'antd'
import { BookOpen, Download, FileCheck2, Upload as UploadIcon } from 'lucide-react'
import './calibration.css'

type Props = { refresh: () => void; openItem: (id: string) => void }
type Source = 'observed' | 'virtual'
type Query = { source: Source | 'auto'; row: number; col: number }
type Stats = {
  observed: number
  virtual: number
  predicted: number
  solver: number
  students: number
  responses: number
  virtual_students: number
  iterations: number
  converged: boolean | null
  validation: {
    target: 'observed' | 'virtual' | 'mixed' | 'none'
    n: number
    mae_b: number | null
    rmse_b: number | null
    mae_a: number | null
    counts?: Partial<Record<Source, number>>
  }
}
type Matrix = {
  source: Source
  items: string[]
  total: number
  item_total: number
  rows: { student: string; theta: number; answers: (0 | 1 | null)[] }[]
  params?: { a: number; b: number; n: number }[]
}
type View = { stats: Stats; matrix: Matrix }
const COLUMNS = 8
const ROWS = 10
const template = 'data:text/csv;charset=utf-8,%EF%BB%BFstudent%2Citem_id%2Ccorrect%0D%0A'
const count = (value: number) => value.toLocaleString('zh-CN')
const fixed = (value: number) => (Math.abs(value) < 0.005 ? '0.00' : value.toFixed(2))
const errorText = (err: unknown) => (err instanceof Error ? err.message : '请求未完成，请重试')

async function request<T>(url: string, init: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    throw new Error(
      typeof data?.detail === 'string' ? data.detail : '请求未完成，HTTP ' + response.status,
    )
  }
  return data
}

function ImportDialog({ onCancel, onSuccess }: { onCancel: () => void; onSuccess: () => void }) {
  const { message } = App.useApp()
  const [file, setFile] = useState<File | null>(null)
  const [replace, setReplace] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit() {
    if (!file || busy) return
    setBusy(true)
    setError('')
    try {
      if (file.size > 32 * 1024 * 1024) throw new Error('文件超过 32 MiB，请分批导入')
      const bytes = await file.arrayBuffer()
      let text: string
      try {
        text = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
      } catch {
        throw new Error('无法读取文件编码，请另存为 UTF-8 格式后重试')
      }
      if (!text.trim()) throw new Error('文件为空，请重新选择')
      if (text.length > 12_000_000) throw new Error('文件超过 1,200 万字符，请分批导入')
      const { imported } = await request<{ imported: number }>('/api/responses', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, replace }),
      })
      message.success('已导入 ' + count(imported) + ' 条作答并完成标定')
      onSuccess()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open
      title="导入作答"
      okText={busy ? '正在标定' : '导入并标定'}
      cancelText="取消"
      okButtonProps={{ disabled: !file }}
      cancelButtonProps={{ disabled: busy }}
      confirmLoading={busy}
      closable={!busy}
      keyboard={!busy}
      onCancel={() => {
        if (!busy) onCancel()
      }}
      onOk={submit}
    >
      <div className="cal-upload">
        <Upload.Dragger
          accept=".csv,.json"
          multiple={false}
          showUploadList={false}
          disabled={busy}
          beforeUpload={(f) => {
            setFile(f)
            setError('')
            return Upload.LIST_IGNORE
          }}
        >
          <div className="cal-file">
            {file ? <FileCheck2 size={24} /> : <UploadIcon size={24} />}
            <strong>{file?.name || '选择文件或拖放到此处'}</strong>
            <span>{file ? '点击重新选择文件' : 'UTF-8 编码的 CSV 或 JSON 文件，每次最多 20 万条'}</span>
          </div>
        </Upload.Dragger>
        <div className="cal-upload-head">
          <strong>文件字段</strong>
          <a href={template} download="作答模板.csv">
            下载 CSV 模板
          </a>
        </div>
        <dl>
          <dt>student</dt>
          <dd>匿名学生编号，例如 S001</dd>
          <dt>item_id</dt>
          <dd>题库中已有的题号，例如 P1028</dd>
          <dt>correct</dt>
          <dd>答对填 1，答错填 0，未作答的记录请省略</dd>
        </dl>
        <Checkbox disabled={busy} checked={replace} onChange={(e) => setReplace(e.target.checked)}>
          覆盖相同学生、相同题号的已有作答
        </Checkbox>
        {error && <Alert type="error" showIcon title={error} />}
      </div>
    </Modal>
  )
}

function Method({ stats }: { stats: Stats }) {
  const v = stats.validation
  return (
    <div className="cal-method">
      <h3>读懂矩阵</h3>
      <p>
        每行是一名学生，每列是一道题。题号可以打开题目详情。标定会使用全部记录，页面只显示其中一部分。
      </p>
      <div className="cal-equation">P(答对) = 1 / (1 + exp(−a(θ − b)))</div>
      <p>
        θ 表示学生能力。能力等于难度 b 时，模型预测答对的概率为 50%。区分度 a
        越大，在这个难度附近，能力差异对答对概率的影响越明显。
      </p>
      <h3>参数从哪里来</h3>
      <p>
        <b>真实作答 · {count(stats.observed)} 题</b>　合并导入记录与在线作答。每名学生每道题仅计一次，
        取首次正式提交，保留已有导入成绩。调试和重交不参与标定。能力先验为标准正态分布，采用
        41 节点数值积分和带先验的 EM 迭代估计 2PL 参数。缺测不参与计算。作答过少时，估计更依赖先验。
      </p>
      {stats.observed > 0 && (
        <p>
          本次拟合迭代 {stats.iterations} 轮，
          {stats.converged ? '已收敛。' : '达到迭代上限，结果需谨慎解读。'}
        </p>
      )}
      <p>
        <b>虚拟作答 · {count(stats.virtual)} 题</b>　只有汇总数据的题目，按平滑后的通过率、初始区分度 1
        和固定随机种子模拟作答，再单独拟合。提交记录可能含重复尝试，无法据此确定真实学生的能力或题目区分度。
      </p>
      <p>
        <b>预测参数 · {count(stats.predicted)} 题</b>
        　缺少作答时使用题面与知识点特征预测。增强题还会根据母题参数、题面变化和 Diff
        强度修正。没有可用的训练数据时，基础值为 a=1、b=0。
      </p>
      {stats.solver > 0 && (
        <p>
          <b>模型估计 · {count(stats.solver)} 题</b>　固定模型的整题作答成功率用于估计难度，假设
          θ=0、a=1。
        </p>
      )}
      <h3>题面预测的留出误差</h3>
      {v.n ? (
        <>
          <p>
            按题面划分训练集与留出集。用训练集拟合岭回归后，在未参与训练的 {count(v.n)}{' '}
            道题上对比预测值和标定值。其中真实作答标定 {count(v.counts?.observed ?? 0)} 题，虚拟作答标定{' '}
            {count(v.counts?.virtual ?? 0)} 题。
          </p>
          <dl>
            <dt>难度 b 平均绝对误差（MAE）</dt>
            <dd>{v.mae_b?.toFixed(3)}</dd>
            <dt>难度 b 均方根误差（RMSE）</dt>
            <dd>{v.rmse_b?.toFixed(3)}</dd>
            <dt>区分度 a 平均绝对误差（MAE）</dt>
            <dd>{v.mae_a?.toFixed(3)}</dd>
          </dl>
          <p>
            误差越小，预测越接近留出集标定值。RMSE
            对较大偏差更敏感。包含虚拟作答时，这些指标不能代表对真实学生的预测效果。
          </p>
        </>
      ) : (
        <p>可用于训练或留出的题目不足，暂时无法计算。</p>
      )}
    </div>
  )
}

function Grid({ matrix, openItem }: { matrix: Matrix; openItem: Props['openItem'] }) {
  return (
    <div className="cal-grid" tabIndex={0} role="region" aria-label="学生与题目作答矩阵">
      <table
        className={matrix.items.length <= 3 ? 'cal-short' : undefined}
        style={{
          minWidth:
            'calc(var(--cal-id) + var(--cal-theta) + ' + matrix.items.length + ' * var(--cal-col))',
        }}
      >
        <thead>
          <tr>
            <th scope="col">{matrix.source === 'virtual' ? '虚拟被试' : '学生编号'}</th>
            <th scope="col">能力 θ</th>
            {matrix.items.map((id, i) => (
              <th key={id} scope="col">
                <button
                  type="button"
                  onClick={() => openItem(id)}
                  title={
                    '查看题目 ' +
                    id +
                    (matrix.params ? '，' + count(matrix.params[i].n) + ' 条作答' : '')
                  }
                >
                  {id}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {matrix.rows.map((row) => (
            <tr key={row.student}>
              <th scope="row" title={row.student}>
                {row.student}
              </th>
              <td>{fixed(row.theta)}</td>
              {row.answers.map((answer, i) => (
                <td
                  key={matrix.items[i]}
                  className={answer === 1 ? 'cal-pass' : answer === 0 ? 'cal-fail' : 'cal-missing'}
                >
                  {answer ?? '—'}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        {matrix.params && (
          <tfoot>
            <tr>
              <th scope="row" colSpan={2}>
                区分度 a
              </th>
              {matrix.params.map((p, i) => (
                <td key={matrix.items[i]}>{fixed(p.a)}</td>
              ))}
            </tr>
            <tr>
              <th scope="row" colSpan={2}>
                难度 b
              </th>
              {matrix.params.map((p, i) => (
                <td key={matrix.items[i]}>{fixed(p.b)}</td>
              ))}
            </tr>
          </tfoot>
        )}
      </table>
    </div>
  )
}

export default function Calibration({ refresh, openItem }: Props) {
  const [query, setQuery] = useState<Query>({ source: 'auto', row: 1, col: 1 })
  const [view, setView] = useState<View>()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [showImport, setShowImport] = useState(false)
  const [showMethod, setShowMethod] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    const params = new URLSearchParams({
      source: query.source,
      offset: String((query.row - 1) * ROWS),
      item_offset: String((query.col - 1) * COLUMNS),
      limit: String(ROWS),
      columns: String(COLUMNS),
    })
    setLoading(true)
    setError('')
    request<View>('/api/matrix?' + params, { signal: controller.signal })
      .then((next) => {
        if (controller.signal.aborted) return
        const m = next.matrix
        // Another tab may have imported responses since the last page was read.
        if (
          query.row > Math.max(1, Math.ceil(m.total / ROWS)) ||
          query.col > Math.max(1, Math.ceil(m.item_total / COLUMNS))
        ) {
          setQuery({ source: m.source, row: 1, col: 1 })
        } else setView(next)
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorText(e))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [query])

  const m = view?.matrix
  const s = view?.stats
  const real = m?.source === 'observed'
  return (
    <section className="calibration">
      <div className="page-head">
        <h1>作答标定</h1>
        <div className="cal-actions">
          <Button href={template} download="作答模板.csv" icon={<Download size={16} />}>
            CSV 模板
          </Button>
          <Button type="primary" icon={<UploadIcon size={16} />} onClick={() => setShowImport(true)}>
            导入作答
          </Button>
        </div>
      </div>
      {error && (
        <Alert
          type="error"
          showIcon
          title={error}
          action={
            <Button size="small" onClick={() => setQuery({ ...query })}>
              重试
            </Button>
          }
        />
      )}
      <Spin spinning={loading}>
        {s && m && !error && (
          <>
            <div className="cal-tabs">
              <Tabs
                activeKey={query.source === 'auto' ? m.source : query.source}
                onChange={(source) => setQuery({ source: source as Source, row: 1, col: 1 })}
                items={[
                  {
                    key: 'observed',
                    label: (
                      <>
                        真实作答 <span>{count(s.observed)} 题</span>
                      </>
                    ),
                  },
                  {
                    key: 'virtual',
                    label: (
                      <>
                        虚拟作答 <span>{count(s.virtual)} 题</span>
                      </>
                    ),
                  },
                ]}
              />
              <Button type="text" icon={<BookOpen size={16} />} onClick={() => setShowMethod(true)}>
                标定方法
              </Button>
            </div>
            {m.total ? (
              <>
                <div className="cal-toolbar">
                  <span>
                    {real
                      ? count(s.students) +
                        ' 名学生，' +
                        count(s.responses) +
                        ' 条作答。未答的题目不参与标定。'
                      : count(s.virtual_students) +
                        ' 名虚拟被试，按提交与通过汇总模拟。区分度仅供参考。'}
                  </span>
                  {m.item_total > COLUMNS && (
                    <div className="cal-pager">
                      题目分页
                      <Pagination
                        size="small"
                        simple
                        pageSize={COLUMNS}
                        total={m.item_total}
                        current={query.col}
                        showSizeChanger={false}
                        onChange={(col) => setQuery({ ...query, source: m.source, col })}
                      />
                    </div>
                  )}
                </div>
                <Grid matrix={m} openItem={openItem} />
                <div className="cal-bottom">
                  <div className="cal-legend">
                    <span>
                      <b className="cal-pass">1</b> 答对
                    </span>
                    <span>
                      <b className="cal-fail">0</b> 答错
                    </span>
                    {real && (
                      <span>
                        <b className="cal-missing">—</b> 未答
                      </span>
                    )}
                  </div>
                  {m.total > ROWS && (
                    <div className="cal-pager">
                      {real ? '学生分页' : '被试分页'}
                      <Pagination
                        size="small"
                        showLessItems
                        pageSize={ROWS}
                        total={m.total}
                        current={query.row}
                        showSizeChanger={false}
                        onChange={(row) => setQuery({ ...query, source: m.source, row })}
                      />
                    </div>
                  )}
                </div>
              </>
            ) : (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={
                  real
                    ? '暂无真实作答。学生正式提交或导入作答后，可查看学生能力和题目参数。'
                    : '没有仅含提交与通过汇总的题目。'
                }
              >
                {real && <Button onClick={() => setShowImport(true)}>选择作答文件</Button>}
              </Empty>
            )}
            {s.validation.n > 0 && (
              <div className="cal-validation">
                <strong>题面预测误差</strong>
                <span>
                  留出 {count(s.validation.n)} 题 （
                  {s.validation.target === 'virtual'
                    ? '虚拟标定'
                    : s.validation.target === 'observed'
                      ? '实测标定'
                      : '混合标定'}
                  ）
                </span>
                <span>
                  难度 MAE <b>{s.validation.mae_b?.toFixed(3)}</b>
                </span>
                <span>
                  难度 RMSE <b>{s.validation.rmse_b?.toFixed(3)}</b>
                </span>
                <span>
                  区分度 MAE <b>{s.validation.mae_a?.toFixed(3)}</b>
                </span>
                <Button type="link" size="small" onClick={() => setShowMethod(true)}>
                  如何解读
                </Button>
              </div>
            )}
          </>
        )}
        {!view && !error && <div className="cal-placeholder" />}
      </Spin>
      {showImport && (
        <ImportDialog
          onCancel={() => setShowImport(false)}
          onSuccess={() => {
            setShowImport(false)
            setQuery({ source: 'observed', row: 1, col: 1 })
            refresh()
          }}
        />
      )}
      <Drawer open={showMethod} onClose={() => setShowMethod(false)} title="标定方法与误差" size={460}>
        {s && <Method stats={s} />}
      </Drawer>
    </section>
  )
}
