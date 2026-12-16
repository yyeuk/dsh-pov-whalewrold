/** Cordis adapter for a single local POV world. The host owns tool permissions. */
import { Buffer } from 'node:buffer'

export const name = 'dsh-pov-whalewrold'
export const inject = ['tools', 'attachments']

const string = description => ({ type: 'string', description })
const posture = { type: 'string', enum: ['站', '坐', '躺'] }
const place = string('地点编号，或无重名的地点名称')
const look = {
  yaw: { oneOf: [{ type: 'number' }, { type: 'string' }], description: '方位词、左、右、身后，或以北为 0 顺时针的度数' },
  pitch: { type: 'number', description: '−90 到 90 度，抬头为正，低头为负' },
}
const shot = {
  ...look,
  vfov: { type: 'number', description: '垂直视场角，15 到 125 度' },
  orientation: { type: 'string', enum: ['横', '竖', '方'] },
}

const specs = [
  ['where', '获取当前地点、姿势、朝向、相邻地点和可用机位。grid 表示无图演示，approx 表示借用了其他姿势的图。', {}],
  ['look', '转头看或直接观察眼前。', look],
  ['move', '沿地图走到指定地点并观察。', { to: place }, ['to']],
  ['posture', '站起、坐下或躺下，可同时指定地点。', { posture, place }, ['posture']],
  ['act', '记录正在做的事，可更换地点、姿势和手持物。不会把新增物体画入原全景。', {
    action: string('动作'), holding: string('手中物品，空字符串表示放下'), posture, place,
  }, ['action']],
  ['photo', '用后置镜头拍摄风景，保存到本地相册。省略角度则沿当前视线。', shot],
  ['selfie', '使用已启用的自拍适配器拍自己。外部服务会收到背景、启动时提供的参考图和提示词，可能收费。默认手持，异地机位默认朝向角色。', {
    ...shot, prompt: string('交给适配器的完整提示词'), cameraNode: place,
    cameraLevel: { type: 'string', enum: ['高', '中', '低'] },
  }],
]

export function makeTools(attachments, port = process.env.DSH_POV_PORT || 8731) {
  const n = Number(port)
  if (!Number.isInteger(n) || n < 1 || n > 65535) throw Error('DSH_POV_PORT 无效')
  return specs.map(([action, description, properties, required = []]) => ({
    name: 'pov_' + action, description,
    timeoutMs: action === 'selfie' ? 150000 : 30000,
    parameters: { type: 'object', additionalProperties: false, properties, required },
    output: {
      schema: { type: 'object', properties: {
        text: { type: 'string' }, images: { type: 'array', items: { type: 'object', additionalProperties: true } },
      }, required: ['text','images'], additionalProperties: false },
      render: (_, result) => [{ type:'text', text:result.text },
        ...result.images.map(attachment => ({ type:'image', attachment }))],
    },
    async execute(args, exec) {
      const res = await fetch('http://127.0.0.1:' + n + '/api/' + action, {
        method:'POST', headers:{ 'Content-Type':'application/json' }, redirect:'error',
        body:JSON.stringify(args), signal:exec.signal,
      })
      const { image, places, error, ...info } = await res.json()
      if (!res.ok || !info.ok) throw Error(error || '第一视角请求失败')
      if (places) {
        info.available = places.filter(p => p.ready).map(p => [p.id,p.name])
        info.unavailableCount = places.length - info.available.length
      }
      const images = []
      if (image) {
        const ref = await attachments.saveImage({
          data:Buffer.from(image.data, 'base64'), mediaType:'image/jpeg',
          name:info.capture?.filename || 'view.jpg',
        })
        images.push(ref)
      }
      return { text:JSON.stringify(info), images }
    },
  }))
}

export function apply(ctx) {
  for (const tool of makeTools(ctx.attachments)) ctx.tools.register(tool)
}
