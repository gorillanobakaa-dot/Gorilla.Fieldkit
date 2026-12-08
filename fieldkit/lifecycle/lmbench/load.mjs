import { randomUUID } from 'node:crypto'
import { readFileSync } from 'node:fs'
const [path, identifier, modelKey, host, ttl] = process.argv.slice(2)
const { load } = JSON.parse(readFileSync(path, 'utf8'))
if (!/^ws:\/\/127\.0\.0\.1:\d+$/.test(host)) {
  throw new Error('A loopback WebSocket endpoint is required')
}
const ws = new WebSocket(host + '/llm')
const send = packet => ws.send(JSON.stringify(packet))
const fail = () => {
  process.exit(1)
}
let authenticating = true
let loaded = false
let lastProgress = -1
ws.addEventListener('open', () => send({
  authVersion: 1, clientIdentifier: randomUUID(), clientPasskey: randomUUID()
}))
ws.addEventListener('message', ({ data }) => {
  const packet = JSON.parse(data)
  if (authenticating) {
    if (!packet.success) fail(packet)
    authenticating = false
    send({
      type: 'channelCreate', endpoint: 'loadModel', channelId: 1,
      creationParameter: {
        modelKey, identifier, ...(Number(ttl) > 0 ? { ttlMs: Number(ttl) } : {}),
        loadConfigStack: { layers: [{ layerName: 'apiOverride', config: load }] }
      }
    })
    return
  }
  if (packet.type === 'channelError' || packet.type === 'communicationWarning') fail(packet)
  if (packet.message?.type === 'progress') {
    const progress = Math.round(packet.message.progress * 10)
    if (progress !== lastProgress) console.log('load progress ' + progress * 10 + '%')
    lastProgress = progress
    return
  }
  if (packet.message?.type === 'resolved') {
    const { modelKey, architecture, quantization, sizeBytes } = packet.message.info
    console.log(JSON.stringify({ modelKey, architecture, quantization, sizeBytes }))
  }
  if (packet.message?.type === 'success') {
    loaded = true
    send({
      type: 'rpcCall', endpoint: 'getLoadConfig', callId: 2,
      parameter: { specifier: { type: 'query', query: { identifier } } }
    })
    setTimeout(fail, 5000).unref()
  }
  if (packet.type === 'rpcResult' && packet.callId === 2) {
    const requested = new Set(load.fields.map(field => field.key))
    const fields = packet.result.fields.filter(field => requested.has(field.key))
    console.log(JSON.stringify({ effectiveLoad: Object.fromEntries(fields.map(f => [f.key, f.value])) }))
    process.exit(0)
  }
  if (packet.type === 'rpcError' && loaded) fail()
  if (packet.type === 'channelClose' && !loaded) process.exit(2)
})
ws.addEventListener('error', () => fail('Local SDK connection failed'))
ws.addEventListener('close', () => fail('Local SDK connection ended'))
process.stdin.on('data', () => {
  if (ws.readyState === WebSocket.OPEN && !authenticating && !loaded) {
    send({ type: 'channelSend', channelId: 1, message: { type: 'cancel' } })
  }
  setTimeout(fail, 400)
})
