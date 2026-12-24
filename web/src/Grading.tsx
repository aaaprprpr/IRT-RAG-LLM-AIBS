import { useEffect, useRef, useState } from 'react'
import { Alert, App, Button, Input, Modal, Popconfirm } from 'antd'
import { FileUp, Plus, Trash2 } from 'lucide-react'
import { Item, Pending, Test, api, useData } from './common'
import './grading.css'

type Status = {
  version: string
  size: number
  samples: number
  builtin: boolean
  students: number
  solved: number
  attempts: number
  recent: Array<{
    id: number
    student: string
    verdict: string
    passed: number
    total: number
    counted: boolean
    created_at: string
  }>
}
const blank = () => ({ input: '', output: '' })

function Review({
  item,
  status,
  onClose,
  onSaved,
}: {
  item: Item
  status: Status
  onClose: () => void
  onSaved: () => void
}) {
  const calc = item.kind === 'calculation'
  const [cases, setCases] = useState<Test[]>(() =>
    calc ? [{ input: '', output: item.tests?.[0]?.output || '' }] : [blank(), blank(), blank()],
  )
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [generated, setGenerated] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const path = 'oj/items/' + item.id
  const limit = 32 - status.samples
  const publishing = busy === 'save'
  const ready = cases.every((t) => t.output.trim()) && (calc || cases.length >= 3)
  const original = useRef(status.version)
  const { message } = App.useApp()

  function update(data: Test[]) {
    setCases(data)
    setGenerated(false)
    setError('')
  }
  async function load(upload: File) {
    setBusy('file')
    try {
      if (upload.size > 12_000_000) throw Error('文件不能超过 12 MB。')
      const parsed = JSON.parse(await upload.text())
      if (
        !Array.isArray(parsed) ||
        !parsed.length ||
        parsed.length > limit ||
        parsed.some((t) => typeof t?.input !== 'string' || typeof t?.output !== 'string')
      )
        throw Error('请上传包含 input 和 output 字符串的数组，最多 ' + limit + ' 组。')
      update(parsed.map((t) => ({ input: t.input, output: t.output })))
    } catch (e) {
      setError(e instanceof SyntaxError ? '无法解析 JSON 文件。' : (e as Error).message)
    } finally {
      setBusy('')
    }
  }
  async function generate() {
    setBusy('generate')
    setError('')
    try {
      const data = await api<{ tests: Test[] }>(path + '/generate', { version: original.current })
      setCases(data.tests)
      setGenerated(true)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy('')
    }
  }
  async function save() {
    if (busy || !ready) return
    setBusy('save')
    setError('')
    try {
      await api(path + '/grading', { version: original.current, tests: cases })
      message.success('评测已启用，可以正式提交了')
      onSaved()
    } catch (e) {
      setError((e as Error).message)
      setBusy('')
    }
  }
  return (
    <Modal
      open
      title={calc ? '确认标准答案' : '审核隐藏测试'}
      width={calc ? 480 : 760}
      onCancel={onClose}
      mask={{ closable: false }}
      keyboard={!busy}
      closable={!busy}
      footer={
        <div className="grade-footer">
          <div>
            {error && (
              <span className="error" role="alert">
                {error}
              </span>
            )}
          </div>
          <Button disabled={!!busy} onClick={onClose}>
            取消
          </Button>
          <Button type="primary" loading={publishing} onClick={save} disabled={!!busy || !ready}>
            {status.size ? '确认替换' : '审核并启用'}
          </Button>
        </div>
      }
    >
      {calc ? (
        <>
          <p>请核对题面与答案。提交时按空白分隔，逐项精确比对。</p>
          <Input.TextArea
            aria-label="标准答案"
            rows={3}
            placeholder="填写标准答案"
            value={cases[0].output}
            disabled={!!busy}
            onChange={(e) => update([{ input: '', output: e.target.value }])}
          />
        </>
      ) : (
        <>
          <p className="hint">
            仅适用于标准输入输出、唯一精确答案的题目。请核实输入范围与边界条件，避免重复公开样例。
          </p>
          <div className="grade-tools">
            <Button
              icon={<FileUp size={15} />}
              disabled={!!busy}
              onClick={() => file.current?.click()}
            >
              导入 JSON
            </Button>
            <input
              hidden
              ref={file}
              type="file"
              accept=".json"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) void load(f)
                e.target.value = ''
              }}
            />
            <a
              download="隐藏测试模板.json"
              href={
                'data:application/json;charset=utf-8,' +
                encodeURIComponent(JSON.stringify([blank(), blank(), blank()], null, 2))
              }
            >
              下载模板
            </a>
            {!status.size && (
              <Popconfirm
                title="生成并交叉核对测试？"
                description={
                  <div style={{ maxWidth: 290 }}>
                    将向 DeepSeek
                    发送题面、约束和公开样例输入。核对通过后会替换当前草稿，仍需你逐组审核。
                  </div>
                }
                okText="开始生成"
                cancelText="取消"
                onConfirm={() => {
                  void generate()
                }}
              >
                <Button disabled={!!busy} loading={busy === 'generate'}>
                  生成候选测试
                </Button>
              </Popconfirm>
            )}
          </div>
          {generated && (
            <Alert
              type="success"
              title="两份程序的输出一致。请检查每组输入是否合法、预期输出是否正确。"
            />
          )}
          <div className="grade-row grade-labels">
            <span>#</span>
            <span>输入</span>
            <span>预期输出</span>
          </div>
          <div className="grade-list">
            {cases.map((test, i) => (
              <div className="grade-row" key={i}>
                <span>{i + 1}</span>
                {(['input', 'output'] as const).map((k) => {
                  const label = k === 'input' ? '输入' : '预期输出'
                  return (
                    <Input.TextArea
                      key={k}
                      value={test[k]}
                      disabled={!!busy}
                      aria-label={'第 ' + (i + 1) + ' 组' + label}
                      placeholder={label}
                      autoSize={{ minRows: 2, maxRows: 7 }}
                      onChange={(e) =>
                        update(cases.map((t, n) => (n === i ? { ...t, [k]: e.target.value } : t)))
                      }
                    />
                  )
                })}
                <Button
                  type="text"
                  icon={<Trash2 size={15} />}
                  disabled={!!busy || cases.length <= 1}
                  aria-label={'删除第 ' + (i + 1) + ' 组'}
                  onClick={() => update(cases.filter((_, n) => n !== i))}
                />
              </div>
            ))}
          </div>
          <div className="grade-tools">
            <Button
              icon={<Plus size={15} />}
              disabled={!!busy || cases.length >= limit}
              onClick={() => update([...cases, blank()])}
            >
              添加测试
            </Button>
            <span className="hint">
              共 {cases.length} 组，可设置 3 至 {limit} 组
            </span>
          </div>
        </>
      )}
      <p className="hint">
        {status.size ? '将替换当前评测。' : ''}收到首次提交后，评测数据将锁定。
      </p>
    </Modal>
  )
}

export default function Grading({ item, refresh }: { item: Item; refresh: () => void }) {
  const [revision, bump] = useState(0)
  const [editing, edit] = useState(false)
  const { data, error } = useData<Status>('oj/items/' + item.id + '/grading', revision)
  useEffect(() => {
    if (editing) return
    const resume = () => bump((v) => v + 1)
    window.addEventListener('focus', resume)
    return () => window.removeEventListener('focus', resume)
  }, [editing])
  if (!data) return <Pending error={error} />
  const calc = item.kind === 'calculation'
  return (
    <div className="grading">
      <div className="grade-heading">
        <div>
          <h3>{data.size ? '已启用正式评测' : '仅限练习'}</h3>
          <span className="hint">
            {calc
              ? data.size
                ? '按标准答案判分'
                : '启用前请确认标准答案'
              : data.samples + ' 组公开样例 · ' + data.size + ' 组隐藏测试'}
          </span>
        </div>
        {!data.builtin && !data.attempts && (
          <Button onClick={() => edit(true)}>
            {data.size ? '替换评测数据' : calc ? '设置标准答案' : '配置隐藏测试'}
          </Button>
        )}
      </div>
      {data.size > 0 && (
        <>
          <p className="hint">
            {data.students} 人作答，{data.solved} 人通过，共 {data.attempts} 次提交。
            每人首次正式提交计入标定，保留已有导入成绩。
          </p>
          {data.attempts > 0 && (
            <>
              <div className="grade-heading">
                <h3>最近提交</h3>
                <Button type="link" onClick={() => bump((v) => v + 1)}>
                  刷新
                </Button>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>学生编号</th>
                      <th>结果</th>
                      <th>通过</th>
                      <th>计入标定</th>
                      <th>提交时间</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recent.map((r) => (
                      <tr key={r.id}>
                        <td>{r.student}</td>
                        <td>{r.verdict}</td>
                        <td>
                          {r.passed}/{r.total}
                        </td>
                        <td>{r.counted ? '是' : '否'}</td>
                        <td>{new Date(r.created_at).toLocaleString('zh-CN', { hour12: false })}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}
      {editing && (
        <Review
          item={item}
          status={data}
          onClose={() => edit(false)}
          onSaved={() => {
            edit(false)
            bump((v) => v + 1)
            refresh()
          }}
        />
      )}
    </div>
  )
}
