/**
 * useAgentChat —— Agent 对话的组合式函数（Composition API）。
 *
 * 职责：封装"发任务 → SSE 流 → 事件分发 → logs 状态"的全部逻辑，
 * 让组件层保持纯 UI。这就是 Vue 3 组合式函数的标准用法：
 * 把"有状态的行为"从组件里抽出来，多个组件可共享、可测试。
 */
import { ref } from 'vue'

export function useAgentChat() {
  /** 事件渲染队列：{type, ...}，type 决定渲染成哪种元素 */
  const logs = ref([])
  const busy = ref(false)

  /** 事件分发：SSE 的每种事件 → 对应的 logs 变更（改数据 = 改页面） */
  function handleEvent(type, data) {
    const arr = logs.value
    const last = arr[arr.length - 1]

    switch (type) {
      case 'token': {
        // 追加到最后一个 assistant 气泡（send() 发送时已预置）
        const a = [...arr].reverse().find(x => x.type === 'assistant')
        if (a) a.text += data.text
        else arr.push({ type: 'assistant', text: data.text })
        break
      }
      case 'tool_call':
        // 工具卡片占位（result 留空），tool_result 到达时回填
        arr.push({
          type: 'tool',
          name: data.name,
          arguments: JSON.stringify(data.arguments),
          result: '',
        })
        break
      case 'tool_result': {
        // 回填最近一个还没结果的工具卡片
        const t = [...arr].reverse().find(x => x.type === 'tool' && x.result === '')
        if (t) t.result = String(data.result ?? '').slice(0, 300)
        break
      }
      case 'status':
        arr.push({ type: 'status', message: data.message ?? '' })
        break
      case 'error':
        arr.push({ type: 'error', message: data.message ?? '' })
        break
      case 'done':
        break // 结束帧：无需渲染，send() 的 finally 统一收尾
    }
  }

  /** 发送任务：POST /api/chat → SSE 流 → 逐帧分发 */
  async function send(message) {
    if (!message || busy.value) return
    busy.value = true

    logs.value.push({ type: 'user', text: message })
    logs.value.push({ type: 'assistant', text: '', streaming: true })   // 预置流式气泡

    try {
      const resp = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message }),
      })
      if (!resp.ok || !resp.body) throw new Error('HTTP ' + resp.status)

      // SSE 解析：fetch + ReadableStream 手动拆帧（POST 无法用 EventSource）
      const reader = resp.body.getReader()
      const dec = new TextDecoder()
      let buf = ''
      for (;;) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        let i
        while ((i = buf.indexOf('\n\n')) >= 0) {        // 空行 = 事件边界
          handleFrame(buf.slice(0, i))
          buf = buf.slice(i + 2)
        }
      }
    } catch (e) {
      logs.value.push({ type: 'error', message: '连接失败：' + e.message })
    } finally {
      const last = logs.value[logs.value.length - 1]
      if (last && last.type === 'assistant') last.streaming = false    // 摘掉打字光标
      busy.value = false
    }
  }

  /** 解析单帧 SSE：event 行 + data 行 */
  function handleFrame(raw) {
    let type = 'message'
    let data = ''
    for (const line of raw.split('\n')) {
      if (line.startsWith('event:')) type = line.slice(6).trim()
      else if (line.startsWith('data:')) data += line.slice(5).trim()
    }
    if (!data) return
    let d
    try { d = JSON.parse(data) } catch { return }       // 非 JSON 帧（心跳等）忽略
    handleEvent(type, d)
  }

  return { logs, busy, send }
}
