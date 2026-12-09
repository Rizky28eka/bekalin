import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { expect, it } from 'vitest'
import { useLoad } from './useLoad'

it('mengabaikan balasan lama bila ada permintaan yang lebih baru', async () => {
  const resolvers: ((v: string) => void)[] = []
  let api: ReturnType<typeof useLoad<string>>
  const C = defineComponent({
    setup() {
      api = useLoad(() => new Promise<string>((r) => resolvers.push(r)))
      return () => h('div')
    },
  })
  mount(C)
  const second = api!.reload() // permintaan kedua
  resolvers[1]('baru')
  await second
  resolvers[0]('lama') // balasan permintaan pertama datang terlambat
  await new Promise((r) => setTimeout(r, 0))
  expect(api!.data.value).toBe('baru')
})
