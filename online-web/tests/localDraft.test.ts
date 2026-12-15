import { describe, expect, it } from 'vitest'
import { draftKey } from '../src/services/localDraft'
describe('草稿隔离',()=>{
  it('按账号、批次、节点和文件区分',()=>{
    const key=draftKey(1,2,'passed','passed.py')
    for(const other of [draftKey(2,2,'passed','passed.py'),draftKey(1,3,'passed','passed.py'),
      draftKey(1,2,'rate','passed.py'),draftKey(1,2,'passed','rate.py')]) expect(other).not.toBe(key)
  })
})

