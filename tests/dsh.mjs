import assert from 'node:assert/strict'
import { makeTools } from '../adapters/dsh/index.js'
const tools = makeTools({
  async saveImage({mediaType, data}) {
    assert.equal(mediaType, 'image/jpeg')
    assert.equal(data.readUInt16BE(0), 0xffd8)
    return { id:'in-memory',mediaType }
  },
}, process.argv[2])
assert.equal(tools.length, 7)
for (const [name, args] of [['where',{}],['move',{to:'s1'}],['posture',{posture:'坐'}],
                           ['act',{action:'看风景'}],['look',{yaw:'西'}],['photo',{}]]) {
  const tool = tools.find(t => t.name === 'pov_' + name)
  const result = await tool.execute(args, {signal:AbortSignal.timeout(8000)})
  assert.equal(JSON.parse(result.text).ok, true)
  const blocks = tool.output.render(args,result)
  assert.equal(blocks.length, name==='where' ? 1 : 2)
}
